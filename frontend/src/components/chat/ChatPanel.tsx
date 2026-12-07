"use client"

import { useState, useRef, useEffect, useCallback, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { chatApi, conversationApi } from '../../services/api'
import { Button } from '../ui/Button'
import { Input } from '../ui/Input'
import { Label } from '../ui/Label'
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../ui/Card'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '../ui/Tabs'
import { LoadingSpinner } from '../ui/LoadingSpinner'
import { ScrollArea } from '../ui/ScrollArea'
import { 
  Send, 
  MessageSquare, 
  Bot, 
  User, 
  FileText, 
  Copy, 
  Check, 
  X,
  Settings,
  Sparkles,
  Trash2,
  Plus,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Loader2,
} from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'

interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  created_at: string
  metadata?: Record<string, unknown>
  context_chunks?: ContextChunk[]
}

interface ContextChunk {
  chunk_id: string
  document_id: string
  document_filename: string
  content: string
  score: number
  rank: number
}

interface Conversation {
  id: string
  workspace_id: string
  user_id: string
  title: string
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
  message_count: number
}

interface ConversationWithMessages {
  conversation: Conversation
  messages: Message[]
}

interface ChatProps {
  workspaceId: string
  initialConversationId?: string
}

export function ChatPanel({ workspaceId, initialConversationId }: ChatProps) {
  const queryClient = useQueryClient()
  const [currentConversationId, setCurrentConversationId] = useState<string | undefined>(initialConversationId)
  const [inputValue, setInputValue] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [showModelSettings, setShowModelSettings] = useState(false)
  const [selectedModel, setSelectedModel] = useState('qwen3:8b')
  const [availableModels, setAvailableModels] = useState<Record<string, any>>({})
  const [useContext, setUseContext] = useState(true)
  const [maxContextChunks, setMaxContextChunks] = useState(5)
  const [temperature, setTemperature] = useState(0.7)
  const [searchType, setSearchType] = useState('hybrid')
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const scrollAreaRef = useRef<HTMLDivElement>(null)

  // Fetch conversations
  const { data: conversationsData, isLoading: conversationsLoading } = useQuery({    queryKey: ['conversations', workspaceId],
    queryFn: () => conversationApi.list(workspaceId),
    enabled: !!workspaceId,
  })

  // Fetch current conversation with messages
  const { data: currentConversation, isLoading: conversationLoading } = useQuery({
    queryKey: ['conversation', currentConversationId],
    queryFn: () => conversationApi.get(currentConversationId!),
    enabled: !!currentConversationId,
  })

  // Fetch available models
  const { data: modelsData } = useQuery({
    queryKey: ['chatModels'],
    queryFn: () => chatApi.listModels(),
    staleTime: 5 * 60 * 1000,
  })

  // Derived data: must be declared before effects that use them
  const conversations = conversationsData?.data?.conversations || []
  const convData = currentConversation?.data
  const convMessages: Message[] = useMemo(
    () => convData?.messages || [],
    [convData?.messages],
  )
  const convTitle: string = convData?.conversation?.title || 'Loading...'

  useEffect(() => {
    if (modelsData?.data?.models) {
      setAvailableModels(modelsData.data.models)
    }
  }, [modelsData])

  // Auto-scroll to bottom when new messages arrive
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [convMessages])

  // Create new conversation
  const createConversationMutation = useMutation({
    mutationFn: (title: string) => conversationApi.create({ title, workspace_id: workspaceId }),
    onSuccess: (data) => {
      const conversation = data.data
      setCurrentConversationId(conversation.id)
      queryClient.invalidateQueries({ queryKey: ['conversations', workspaceId] })
      toast.success('New conversation created')
    },
    onError: () => toast.error('Failed to create conversation'),
  })

  // Send message (non-streaming)
  const sendMutation = useMutation({
    mutationFn: (data: {
      message: string
      workspace_id: string
      conversation_id?: string
      use_context: boolean
      max_context_chunks: number
      temperature: number
      max_tokens: number
      search_type: string
    }) => chatApi.send(data),
    onSuccess: (data) => {
      const response = data.data
      setCurrentConversationId(response.conversation_id)
      queryClient.invalidateQueries({ queryKey: ['conversation', response.conversation_id] })
      queryClient.invalidateQueries({ queryKey: ['conversations', workspaceId] })
      setInputValue('')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to send message')
    },
    onSettled: () => setIsStreaming(false),
  })

  // Send message (streaming)
  const sendStream = useCallback(async () => {
    if (!inputValue.trim() || isStreaming) return
    
    const message = inputValue.trim()
    setInputValue('')
    setIsStreaming(true)

    // Optimistically add user message
    const tempUserMessage: Message = {
      id: 'temp-user',
      role: 'user',
      content: message,
      created_at: new Date().toISOString(),
    }

    // We'll update the cache directly for streaming
    if (currentConversationId) {
      queryClient.setQueryData(['conversation', currentConversationId], (old: ConversationWithMessages | undefined) => {
        if (!old) return old
        return {
          ...old,
          messages: [...old.messages, tempUserMessage],
        }
      })
    }

    try {
      await chatApi.stream(
        {
          message,
          workspace_id: workspaceId,
          conversation_id: currentConversationId,
          use_context: useContext,
          max_context_chunks: maxContextChunks,
          temperature,
          max_tokens: 2000,
          search_type: searchType,
        },
        (chunk) => {
          if (chunk.type === 'init') {
            if (chunk.conversation_id && chunk.conversation_id !== currentConversationId) {
              setCurrentConversationId(chunk.conversation_id)
            }
          } else if (chunk.type === 'context') {
            // Context received - could show indicator
          } else if (chunk.type === 'content') {
            // Stream content
            if (currentConversationId || chunk.conversation_id) {
              const convId = chunk.conversation_id || currentConversationId!
              queryClient.setQueryData(['conversation', convId], (old: ConversationWithMessages | undefined) => {
                if (!old) return old
                const messages = [...old.messages]
                const lastMsg = messages[messages.length - 1]
                
                if (lastMsg && lastMsg.id === 'temp-assistant') {
                  // Update existing assistant message
                  messages[messages.length - 1] = {
                    ...lastMsg,
                    content: lastMsg.content + chunk.content,
                  }
                } else {
                  // Add new assistant message
                  messages.push({
                    id: 'temp-assistant',
                    role: 'assistant',
                    content: chunk.content,
                    created_at: new Date().toISOString(),
                  })
                }
                return { ...old, messages }
              })
            }
          } else if (chunk.type === 'complete') {
            // Streaming complete - invalidate to get real data
            const convId = chunk.conversation_id || currentConversationId
            if (convId) {
              queryClient.invalidateQueries({ queryKey: ['conversation', convId] })
              queryClient.invalidateQueries({ queryKey: ['conversations', workspaceId] })
            }
          } else if (chunk.type === 'error') {
            toast.error((chunk as any).error || 'Stream error')
          }
        }
      )
    } catch (error) {
      toast.error('Failed to send message')
      setIsStreaming(false)
    }
  }, [
    inputValue, 
    isStreaming, 
    currentConversationId, 
    workspaceId, 
    useContext, 
    maxContextChunks, 
    temperature, 
    searchType,
    queryClient
  ])

  // Delete conversation
  const deleteMutation = useMutation({
    mutationFn: (id: string) => conversationApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['conversations', workspaceId] })
      if (currentConversationId) {
        setCurrentConversationId(undefined)
      }
      toast.success('Conversation deleted')
    },
    onError: () => toast.error('Failed to delete conversation'),
  })

  const handleNewConversation = () => {
    const title = `New Chat ${formatDistanceToNow(new Date(), { addSuffix: true })}`
    createConversationMutation.mutate(title)
  }

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault()
    if (!inputValue.trim()) return
    
    if (currentConversationId || isStreaming) {
      sendStream()
    } else {
      sendMutation.mutate({
        message: inputValue.trim(),
        workspace_id: workspaceId,
        use_context: useContext,
        max_context_chunks: maxContextChunks,
        temperature,
        max_tokens: 2000,
        search_type: searchType,
      })
    }
  }

  const handleConversationClick = (id: string) => {
    setCurrentConversationId(id)
  }

  const handleDeleteConversation = (e: React.MouseEvent, id: string) => {
    e.stopPropagation()
    if (window.confirm('Delete this conversation?')) {
      deleteMutation.mutate(id)
    }
  }

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text)
    toast.success('Copied to clipboard')
  }

  return (
    <div className="flex flex-col h-full min-h-[600px] bg-background">
      {/* Sidebar - Conversation List */}
      <div className="hidden lg:flex lg:w-80 flex-col border-r border-border">
        <div className="p-4 border-b border-border flex items-center justify-between">
          <Tabs defaultValue="chats" className="w-full">
            <TabsList className="grid w-full grid-cols-2">
              <TabsTrigger value="chats" className="text-sm py-2">Chats</TabsTrigger>
              <TabsTrigger value="settings" className="text-sm py-2">
                <Settings className="h-4 w-4 mr-1" /> Settings
              </TabsTrigger>
            </TabsList>
          </Tabs>
        </div>

        <div className="flex-1 overflow-y-auto p-3 space-y-1">
          <Button 
            variant="outline" 
            className="w-full justify-start gap-2 px-3 py-2"
            onClick={handleNewConversation}
            disabled={createConversationMutation.isPending}
          >
            <Plus className="h-4 w-4" />
            <span className="truncate">New Conversation</span>
          </Button>

          {conversationsLoading ? (
            <div className="flex items-center justify-center py-8">
              <LoadingSpinner size="sm" />
            </div>
          ) : conversations.length === 0 ? (
            <div className="text-center py-8 text-muted-foreground text-sm">
              No conversations yet
            </div>
          ) : (
            conversations.map((conv: Conversation) => (
              <Button
                key={conv.id}
                variant={currentConversationId === conv.id ? 'default' : 'ghost'}
                className="w-full justify-start gap-2 px-3 py-2 text-left"
                onClick={() => handleConversationClick(conv.id)}
              >
                <MessageSquare className="h-4 w-4 flex-shrink-0" />
                <div className="flex-1 min-w-0 text-left">
                  <p className="font-medium truncate">{conv.title}</p>
                  <p className="text-xs text-muted-foreground truncate">
                    {conv.message_count} messages · {formatDistanceToNow(new Date(conv.updated_at), { addSuffix: true })}
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  className="opacity-0 hover:opacity-100 transition-opacity"
                  onClick={(e) => handleDeleteConversation(e, conv.id)}
                  aria-label="Delete conversation"
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </Button>
            ))
          )}
        </div>
      </div>

      {/* Mobile conversation selector */}
      <div className="lg:hidden p-4 border-b border-border">
        <select
          value={currentConversationId || ''}
          onChange={(e) => handleConversationClick(e.target.value)}
          className="w-full px-3 py-2 border border-input rounded-md bg-background"
        >
          <option value="">Select conversation...</option>
          {conversations.map((conv: Conversation) => (
            <option key={conv.id} value={conv.id}>{conv.title}</option>
          ))}
        </select>
      </div>

      {/* Chat Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Chat Header */}
        <div className="p-4 border-b border-border flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-primary/10 rounded-lg">
              <Sparkles className="h-5 w-5 text-primary" />
            </div>
            <div>
              <h2 className="font-semibold">
                {currentConversationId 
                  ? convTitle
                  : 'Select a conversation'}
              </h2>
              <p className="text-sm text-muted-foreground">
                {currentConversationId 
                  ? `${convMessages.length} messages`
                  : 'Start a new chat or select from the sidebar'}
              </p>
            </div>
          </div>
          
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setShowModelSettings(!showModelSettings)}
              className="relative"
            >
              <Settings className="h-4 w-4" />
            </Button>
            {currentConversationId && (
              <Button
                variant="ghost"
                size="icon"
                onClick={handleNewConversation}
                disabled={createConversationMutation.isPending}
              >
                <Plus className="h-4 w-4" />
              </Button>
            )}
          </div>
        </div>

        {/* Model Settings Panel */}
        {showModelSettings && (
          <div className="p-4 border-b border-border bg-muted/30 space-y-4">
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <Label className="text-sm font-medium">Model</Label>
                <select
                  value={selectedModel}
                  onChange={(e) => setSelectedModel(e.target.value)}
                  className="mt-1 w-full px-3 py-2 border border-input rounded-md bg-background text-sm"
                >
                  {Object.entries(availableModels).map(([key, info]) => (
                    <option key={key} value={key}>
                      {key} - {info.description}
                    </option>
                  ))}
                </select>
              </div>
              
              <div>
                <Label className="text-sm font-medium">Search Type</Label>
                <select
                  value={searchType}
                  onChange={(e) => setSearchType(e.target.value)}
                  className="mt-1 w-full px-3 py-2 border border-input rounded-md bg-background text-sm"
                >
                  <option value="hybrid">Hybrid (Nexus native + optional vectors)</option>
                  <option value="semantic">Semantic (native fallback when disabled)</option>
                  <option value="keyword">Keyword Only</option>
                </select>
              </div>

              <div>
                <Label className="text-sm font-medium flex items-center justify-between">
                  Use Document Context
                  <input
                    type="checkbox"
                    checked={useContext}
                    onChange={(e) => setUseContext(e.target.checked)}
                    className="h-4 w-4 rounded border-gray-300 text-primary focus:ring-primary"
                  />
                </Label>
              </div>

              <div>
                <Label className="text-sm font-medium">
                  Max Context Chunks: {maxContextChunks}
                </Label>
                <input
                  type="range"
                  min="1"
                  max="20"
                  value={maxContextChunks}
                  onChange={(e) => setMaxContextChunks(Number(e.target.value))}
                  className="mt-1 w-full h-2 bg-muted rounded-lg appearance-none cursor-pointer accent-primary"
                />
              </div>

              <div>
                <Label className="text-sm font-medium">
                  Temperature: {temperature.toFixed(1)}
                </Label>
                <input
                  type="range"
                  min="0"
                  max="2"
                  step="0.1"
                  value={temperature}
                  onChange={(e) => setTemperature(Number(e.target.value))}
                  className="mt-1 w-full h-2 bg-muted rounded-lg appearance-none cursor-pointer accent-primary"
                />
              </div>
            </div>
          </div>
        )}

        {/* Messages */}
        <ScrollArea className="flex-1 overflow-y-auto p-4 space-y-4" ref={scrollAreaRef}>
          {currentConversationId && currentConversation ? (
            convMessages.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-full text-center text-muted-foreground">
                <Bot className="h-16 w-16 mb-4 opacity-50" />
                <h3 className="text-lg font-medium mb-2">Start a conversation</h3>
                <p className="max-w-xs">
                  Ask questions about your documents, get summaries, 
                  or explore your workspace knowledge.
                </p>
              </div>
            ) : (
              <>
                {convMessages.map((msg: Message, index: number) => (
                  <MessageBubble
                    key={`${msg.id}-${index}`}
                    message={msg}
                    isStreaming={msg.id === 'temp-assistant' && isStreaming}
                    onCopy={() => copyToClipboard(msg.content)}
                  />
                ))}
                <div ref={messagesEndRef} />
              </>
            )
          ) : (
            <div className="flex flex-col items-center justify-center h-full text-center text-muted-foreground">
              <MessageSquare className="h-16 w-16 mb-4 opacity-50" />
              <h3 className="text-lg font-medium mb-2">Welcome to NexusAI Chat</h3>
              <p className="max-w-xs">
                Select a conversation from the sidebar or create a new one 
                to start chatting with your documents.
              </p>
            </div>
          )}
        </ScrollArea>

        {/* Input Area */}
        <div className="p-4 border-t border-border bg-background">
          <form onSubmit={handleSend} className="flex flex-col gap-3">
            {/* Context indicator */}
            {useContext && (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <FileText className="h-3 w-3" />
                <span>Using document context ({searchType})</span>
                <span>·</span>
                <span>Max {maxContextChunks} chunks</span>
                <span>·</span>
                <span>Temp: {temperature}</span>
              </div>
            )}

            <div className="flex items-end gap-2">
              <textarea
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    handleSend(e)
                  }
                }}
                placeholder={currentConversationId ? "Ask about your documents..." : "Create or select a conversation first"}
                disabled={isStreaming || !currentConversationId}
                rows={1}
                className="flex-1 min-h-[44px] max-h-[200px] px-4 py-3 border border-input rounded-lg bg-background resize-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 text-sm"
                style={{ lineHeight: '1.5' }}
              />
              <Button
                type="submit"
                size="icon"
                disabled={!inputValue.trim() || isStreaming || !currentConversationId}
                className="h-10 w-10 flex-shrink-0"
                aria-label="Send message"
              >
                {isStreaming ? (
                  <Loader2 className="h-5 w-5 animate-spin" />
                ) : (
                  <Send className="h-5 w-5" />
                )}
              </Button>
            </div>
            
            <p className="text-xs text-muted-foreground text-center">
              Press Enter to send, Shift+Enter for new line
            </p>
          </form>
        </div>
      </div>
    </div>
  )
}

function MessageBubble({ 
  message, 
  isStreaming, 
  onCopy 
}: { 
  message: Message
  isStreaming: boolean
  onCopy: () => void
}) {
  const isUser = message.role === 'user'
  
  return (
    <div className={`flex gap-3 ${isUser ? 'flex-row-reverse' : ''}`}>
      <div 
        className={`flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center ${
          isUser 
            ? 'bg-primary text-primary-foreground' 
            : 'bg-muted text-muted-foreground'
        }`}
      >
        {isUser ? (
          <User className="h-4 w-4" />
        ) : (
          <Bot className="h-4 w-4" />
        )}
      </div>
      
      <div className={`flex-1 max-w-[80%] ${isUser ? 'text-right' : ''}`}>
        <div 
          className={`inline-block px-4 py-2 rounded-2xl ${
            isUser
              ? 'bg-primary text-primary-foreground rounded-tr-sm'
              : 'bg-muted rounded-tl-sm'
          }`}
        >
          <div className="prose prose-sm max-w-none whitespace-pre-wrap">
            {message.content}
          </div>
          
          {/* Context chunks */}
          {message.context_chunks && message.context_chunks.length > 0 && !isUser && (
            <div className="mt-2 pt-2 border-t border-border/50">
              <details className="text-xs text-muted-foreground">
                <summary className="cursor-pointer flex items-center gap-1 hover:text-foreground">
                  <FileText className="h-3 w-3" />
                  Sources ({message.context_chunks.length})
                </summary>
                <div className="mt-2 space-y-1 ml-4">
                  {message.context_chunks.map((chunk: any, i: number) => (
                    <div key={chunk.chunk_id} className="flex items-center gap-2 text-xs">
                      <span className="text-muted-foreground/50">#{chunk.rank}</span>
                      <span className="font-mono text-primary/70">{chunk.document_filename}</span>
                      <span className="text-muted-foreground/50">({(chunk.score * 100).toFixed(0)}%)</span>
                    </div>
                  ))}
                </div>
              </details>
            </div>
          )}
        </div>
        
        <div className="flex items-center gap-1 mt-1 opacity-0 group-hover:opacity-100 transition-opacity">
          <span className="text-xs text-muted-foreground">
            {formatDistanceToNow(new Date(message.created_at), { addSuffix: true })}
          </span>
          {!isUser && !isStreaming && (
            <Button
              variant="ghost"
              size="icon"
              className="h-6 w-6 p-0"
              onClick={onCopy}
              aria-label="Copy message"
            >
              <Copy className="h-3 w-3" />
            </Button>
          )}
          {isStreaming && (
            <Loader2 className="h-3 w-3 animate-spin text-muted-foreground" />
          )}
        </div>
      </div>
    </div>
  )
}