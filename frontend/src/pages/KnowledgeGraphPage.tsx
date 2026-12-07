import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import * as d3 from 'd3'
import toast from 'react-hot-toast'
import { workspaceApi } from '../services/api'
import { api } from '../services/api'
import { Button } from '../components/ui/Button'
import { LoadingSpinner } from '../components/ui/LoadingSpinner'
import { Card, CardHeader, CardTitle, CardContent } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { Network, RefreshCw, Zap, Search } from 'lucide-react'

// ─── Types ───────────────────────────────────────────────────────────────────

interface GraphNode extends d3.SimulationNodeDatum {
  id: string
  name: string
  type: string
  frequency: number
}

interface GraphEdge extends d3.SimulationLinkDatum<GraphNode> {
  id: string
  source: string | GraphNode
  target: string | GraphNode
  type: string
  weight: number
}

interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
  workspace_id: string
}

const TYPE_COLORS: Record<string, string> = {
  technology:   '#6366f1',
  concept:      '#8b5cf6',
  person:       '#ec4899',
  organization: '#f59e0b',
  location:     '#10b981',
  date:         '#64748b',
  topic:        '#06b6d4',
  other:        '#94a3b8',
}

function typeColor(t: string) {
  return TYPE_COLORS[t] ?? TYPE_COLORS.other
}

// ─── Component ───────────────────────────────────────────────────────────────

export function KnowledgeGraphPage() {
  const svgRef = useRef<SVGSVGElement>(null)
  const queryClient = useQueryClient()

  const [selectedWorkspace, setSelectedWorkspace] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedType, setSelectedType] = useState('')
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null)
  const [visibleNodes, setVisibleNodes] = useState(0)
  const [visibleEdges, setVisibleEdges] = useState(0)

  const { data: workspacesData } = useQuery({
    queryKey: ['workspaces'],
    queryFn: () => workspaceApi.list(),
  })
  const workspaces: any[] = useMemo(
    () => workspacesData?.data?.workspaces || [],
    [workspacesData?.data?.workspaces],
  )

  useEffect(() => {
    if (workspaces.length > 0 && !selectedWorkspace) {
      setSelectedWorkspace(workspaces[0].id)
    }
  }, [workspaces, selectedWorkspace])

  const { data: graphResp, isLoading, refetch } = useQuery({
    queryKey: ['knowledge-graph', selectedWorkspace],
    queryFn: () => api.get<GraphData>(`/knowledge-graph/${selectedWorkspace}/graph`),
    enabled: !!selectedWorkspace,
    staleTime: 60_000,
  })

  const buildMutation = useMutation({
    mutationFn: () => api.post(`/knowledge-graph/${selectedWorkspace}/build`),
    onSuccess: (res: any) => {
      queryClient.invalidateQueries({ queryKey: ['knowledge-graph', selectedWorkspace] })
      toast.success(`Graph built: ${res.data.entities} entities, ${res.data.relationships} relationships`)
    },
    onError: () => toast.error('Failed to build graph'),
  })

  const graph = graphResp?.data

  const filteredNodes: GraphNode[] = useMemo(
    () => (graph?.nodes ?? []).filter((n: GraphNode) => {
      const matchSearch = !searchQuery || n.name.toLowerCase().includes(searchQuery.toLowerCase())
      const matchType = !selectedType || n.type === selectedType
      return matchSearch && matchType
    }),
    [graph?.nodes, searchQuery, selectedType],
  )
  const filteredIds = useMemo(() => new Set(filteredNodes.map(n => n.id)), [filteredNodes])
  const filteredEdges: GraphEdge[] = useMemo(
    () => (graph?.edges ?? []).filter((e: GraphEdge) => {
      const src = typeof e.source === 'string' ? e.source : (e.source as GraphNode).id
      const tgt = typeof e.target === 'string' ? e.target : (e.target as GraphNode).id
      return filteredIds.has(src) && filteredIds.has(tgt)
    }),
    [graph?.edges, filteredIds],
  )

  // D3 force graph
  useEffect(() => {
    if (!svgRef.current) return
    const svg = d3.select(svgRef.current)
    svg.selectAll('*').remove()
    if (filteredNodes.length === 0) return

    const rect = svgRef.current.getBoundingClientRect()
    const W = rect.width || 800
    const H = rect.height || 500

    const g = svg.append('g')
    svg.call(
      d3.zoom<SVGSVGElement, unknown>()
        .scaleExtent([0.1, 4])
        .on('zoom', ev => g.attr('transform', ev.transform))
    )

    const nodes: GraphNode[] = filteredNodes.map(n => ({ ...n }))
    const edges: GraphEdge[] = filteredEdges.map(e => ({ ...e }))

    const sim = d3.forceSimulation<GraphNode>(nodes)
      .force('link', d3.forceLink<GraphNode, GraphEdge>(edges)
        .id(d => d.id).distance(90).strength(0.4))
      .force('charge', d3.forceManyBody<GraphNode>().strength(-220))
      .force('center', d3.forceCenter(W / 2, H / 2))
      .force('collide', d3.forceCollide<GraphNode>().radius(d => Math.sqrt(d.frequency) * 5 + 14))

    const link = g.append('g')
      .selectAll<SVGLineElement, GraphEdge>('line')
      .data(edges).join('line')
      .attr('stroke', '#94a3b8').attr('stroke-opacity', 0.4)
      .attr('stroke-width', (d: GraphEdge) => Math.sqrt((d as any).weight ?? 1) * 1.5)

    const node = g.append('g')
      .selectAll<SVGGElement, GraphNode>('g')
      .data(nodes).join('g')
      .attr('cursor', 'pointer')
      .on('click', (_ev, d) => setSelectedNode(d))
      .call(
        d3.drag<SVGGElement, GraphNode>()
          .on('start', (ev, d) => { if (!ev.active) sim.alphaTarget(0.3).restart(); d.fx = d.x; d.fy = d.y })
          .on('drag', (ev, d) => { d.fx = ev.x; d.fy = ev.y })
          .on('end', (ev, d) => { if (!ev.active) sim.alphaTarget(0); d.fx = null; d.fy = null })
      )

    node.append('circle')
      .attr('r', d => Math.sqrt(d.frequency) * 5 + 8)
      .attr('fill', d => typeColor(d.type))
      .attr('fill-opacity', 0.85)
      .attr('stroke', '#fff').attr('stroke-width', 2)

    node.append('text')
      .attr('dy', '0.35em').attr('text-anchor', 'middle')
      .attr('font-size', d => Math.min(11, Math.sqrt(d.frequency) * 3 + 7))
      .attr('fill', '#fff').attr('pointer-events', 'none')
      .text(d => d.name.length > 12 ? d.name.slice(0, 10) + '…' : d.name)

    sim.on('tick', () => {
      link
        .attr('x1', d => (d.source as GraphNode).x ?? 0)
        .attr('y1', d => (d.source as GraphNode).y ?? 0)
        .attr('x2', d => (d.target as GraphNode).x ?? 0)
        .attr('y2', d => (d.target as GraphNode).y ?? 0)
      node.attr('transform', d => `translate(${d.x ?? 0},${d.y ?? 0})`)
    })

    setVisibleNodes(nodes.length)
    setVisibleEdges(edges.length)

    return () => { sim.stop() }
  }, [filteredNodes, filteredEdges])

  const entityTypes = [...new Set((graph?.nodes ?? []).map((n: GraphNode) => n.type))].sort()

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-3xl font-bold tracking-tight flex items-center gap-2">
            <Network className="h-7 w-7 text-primary" />
            Knowledge Graph
          </h1>
          <p className="text-muted-foreground mt-1">Entities and relationships extracted from your documents</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={selectedWorkspace}
            onChange={e => setSelectedWorkspace(e.target.value)}
            className="px-3 py-2 border border-input rounded-md bg-background text-sm"
          >
            {workspaces.map((ws: any) => (
              <option key={ws.id} value={ws.id}>{ws.name}</option>
            ))}
          </select>
          <Button onClick={() => buildMutation.mutate()} disabled={!selectedWorkspace || buildMutation.isPending} loading={buildMutation.isPending}>
            <Zap className="h-4 w-4 mr-2" />Build Graph
          </Button>
          <Button variant="outline" onClick={() => refetch()} disabled={isLoading}>
            <RefreshCw className={`h-4 w-4 ${isLoading ? 'animate-spin' : ''}`} />
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
        {/* Sidebar */}
        <div className="space-y-3">
          <Card>
            <CardContent className="p-4 space-y-2 text-sm">
              <div className="flex justify-between"><span className="text-muted-foreground">Visible nodes</span><span className="font-medium">{visibleNodes}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Visible edges</span><span className="font-medium">{visibleEdges}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Total nodes</span><span className="font-medium">{graph?.nodes?.length ?? 0}</span></div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2 p-4"><CardTitle className="text-sm">Filter</CardTitle></CardHeader>
            <CardContent className="p-4 pt-0 space-y-2">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
                <Input value={searchQuery} onChange={e => setSearchQuery(e.target.value)} placeholder="Search…" className="pl-8 h-8 text-sm" />
              </div>
              <select value={selectedType} onChange={e => setSelectedType(e.target.value)} className="w-full px-2 py-1 border border-input rounded bg-background text-sm">
                <option value="">All types</option>
                {entityTypes.map(t => <option key={t} value={t}>{t}</option>)}
              </select>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2 p-4"><CardTitle className="text-sm">Legend</CardTitle></CardHeader>
            <CardContent className="p-4 pt-0 space-y-1.5">
              {Object.entries(TYPE_COLORS).map(([type, color]) => (
                <div key={type} className="flex items-center gap-2 text-xs cursor-pointer" onClick={() => setSelectedType(selectedType === type ? '' : type)}>
                  <div className="h-3 w-3 rounded-full flex-shrink-0" style={{ background: color }} />
                  <span className={`capitalize ${selectedType === type ? 'font-bold' : ''}`}>{type}</span>
                </div>
              ))}
            </CardContent>
          </Card>

          {selectedNode && (
            <Card>
              <CardHeader className="pb-2 p-4"><CardTitle className="text-sm">Selected</CardTitle></CardHeader>
              <CardContent className="p-4 pt-0 space-y-2 text-xs">
                <div className="flex items-center gap-2">
                  <div className="h-3 w-3 rounded-full" style={{ background: typeColor(selectedNode.type) }} />
                  <span className="font-semibold text-sm">{selectedNode.name}</span>
                </div>
                <div className="flex justify-between text-muted-foreground"><span>Type</span><span className="capitalize">{selectedNode.type}</span></div>
                <div className="flex justify-between text-muted-foreground"><span>Frequency</span><span>{selectedNode.frequency}</span></div>
                <Button variant="ghost" size="sm" className="w-full text-xs mt-1" onClick={() => setSelectedNode(null)}>Deselect</Button>
              </CardContent>
            </Card>
          )}
        </div>

        {/* Graph */}
        <div className="lg:col-span-3">
          <Card className="overflow-hidden" style={{ height: 560 }}>
            {isLoading ? (
              <div className="flex items-center justify-center h-full"><LoadingSpinner size="lg" /></div>
            ) : !graph?.nodes?.length ? (
              <div className="flex flex-col items-center justify-center h-full text-center p-8">
                <Network className="h-16 w-16 text-muted-foreground/30 mb-4" />
                <h3 className="text-lg font-medium mb-2">No graph data yet</h3>
                <p className="text-muted-foreground text-sm mb-6 max-w-xs">
                  Select a workspace and click <strong>Build Graph</strong> to extract entities from your documents.
                </p>
                <Button onClick={() => buildMutation.mutate()} disabled={!selectedWorkspace || buildMutation.isPending} loading={buildMutation.isPending}>
                  <Zap className="h-4 w-4 mr-2" />Build Graph
                </Button>
              </div>
            ) : (
              <svg ref={svgRef} className="w-full h-full" style={{ background: 'var(--background)' }} />
            )}
          </Card>
          <p className="text-xs text-muted-foreground mt-2 text-center">Scroll to zoom · drag nodes · click to inspect · click legend to filter by type</p>
        </div>
      </div>
    </div>
  )
}
