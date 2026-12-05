// ============================================================================
// NexusAI Frontend - Workspace Page
// ============================================================================

import { useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import toast from "react-hot-toast";
import { workspaceApi, documentApi, searchApi } from "../services/api";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import {
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardContent,
  CardFooter,
} from "../components/ui/Card";
import {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "../components/ui/Dialog";
import { LoadingSpinner } from "../components/ui/LoadingSpinner";
import {
  Tabs,
  TabsList,
  TabsTrigger,
  TabsContent,
} from "../components/ui/Tabs";
import { ChatPanel } from "../components/chat/ChatPanel";
import { SearchTab } from "../components/chat/SearchTab";
import {
  Plus,
  Upload,
  FileText,
  Search,
  MoreVertical,
  Trash2,
  Download,
  Eye,
  Settings,
  MessageSquare,
  Network,
  X,
} from "lucide-react";
import { formatDistanceToNow, format } from "date-fns";
import type { Workspace, Document } from "../types";

interface StatCardProps {
  title: string;
  value: number | string;
  icon: React.ComponentType<{ className?: string }>;
}

function StatCard({ title, value, icon: Icon }: StatCardProps) {
  return (
    <Card>
      <CardContent className="p-6">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm text-muted-foreground">{title}</p>
            <p className="text-2xl font-bold">{value}</p>
          </div>
          <Icon className="h-8 w-8 text-muted-foreground/50" />
        </div>
      </CardContent>
    </Card>
  );
}

interface DocumentRowProps {
  document: Document;
  onDelete: () => void;
  onView: () => void;
}

function DocumentRow({ document, onDelete, onView }: DocumentRowProps) {
  const getStatusColor = (status: string): string => {
    switch (status) {
      case "indexed":
        return "bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400";
      case "processing":
        return "bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400";
      case "pending":
        return "bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400";
      case "failed":
        return "bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400";
      default:
        return "bg-gray-100 text-gray-800";
    }
  };

  const getFileIcon = (type: string): string => {
    switch (type) {
      case "pdf":
        return "text-red-500";
      case "docx":
        return "text-blue-500";
      case "txt":
        return "text-gray-500";
      case "md":
        return "text-purple-500";
      case "csv":
        return "text-green-500";
      case "xlsx":
        return "text-green-600";
      default:
        return "text-gray-500";
    }
  };

  return (
    <div className="flex items-center gap-4 p-4 hover:bg-accent/50 rounded-lg transition-colors">
      <FileText className={`h-10 w-10 ${getFileIcon(document.file_type)}`} />
      <div className="flex-1 min-w-0">
        <p className="font-medium truncate">{document.original_filename}</p>
        <div className="flex items-center gap-4 text-sm text-muted-foreground">
          <span>{(document.file_size / 1024).toFixed(1)} KB</span>
          <span>{document.chunk_count} chunks</span>
          <span className={`px-2 py-0.5 rounded text-xs ${getStatusColor(document.status)}`}>
            {document.status}
          </span>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <button
          className="p-2 rounded hover:bg-accent text-muted-foreground hover:text-foreground"
          onClick={onView}
          aria-label="View document"
        >
          <Eye className="h-4 w-4" />
        </button>
        <button
          className="p-2 rounded hover:bg-accent text-muted-foreground hover:text-destructive"
          onClick={onDelete}
          aria-label="Delete document"
        >
          <Trash2 className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}

export function WorkspacePage() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [uploadDialogOpen, setUploadDialogOpen] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [viewDoc, setViewDoc] = useState<Document | null>(null);

  // Fetch workspace
  const { data: workspace, isLoading: workspaceLoading } = useQuery({
    queryKey: ["workspace", workspaceId],
    queryFn: () => workspaceApi.get(workspaceId!),
    enabled: !!workspaceId,
  });

  // Fetch documents
  const { data: documentsData, isLoading: docsLoading } = useQuery({
    queryKey: ["documents", workspaceId],
    queryFn: () => documentApi.list(workspaceId!),
    enabled: !!workspaceId,
  });

  // Upload mutation
  const uploadMutation = useMutation({
    mutationFn: ({ file, onProgress }: { file: File; onProgress?: (progress: number) => void }) =>
      documentApi.upload(workspaceId!, file, onProgress),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["documents", workspaceId] });
      toast.success("Document uploaded");
      setUploadDialogOpen(false);
      setSelectedFile(null);
      setUploadProgress(0);
    },
    onError: (error: Error) => {
      toast.error(error.message || "Upload failed");
      setUploadProgress(0);
    },
  });

  // Delete document mutation
  const deleteMutation = useMutation({
    mutationFn: (id: string) => documentApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["documents", workspaceId] });
      toast.success("Document deleted");
    },
    onError: (error: Error) => {
      toast.error(error.message || "Failed to delete document");
    },
  });

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      setSelectedFile(file);
    }
  };

  const handleUpload = () => {
    if (selectedFile) {
      uploadMutation.mutate({ file: selectedFile, onProgress: setUploadProgress });
    }
  };

  const handleDelete = (id: string, name: string) => {
    if (window.confirm(`Delete "${name}"?`)) {
      deleteMutation.mutate(id);
    }
  };

  if (workspaceLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    );
  }

  if (!workspace) {
    return (
      <div className="text-center py-12">
        <p className="text-destructive">Workspace not found</p>
      </div>
    );
  }

  const ws = workspace.data;
  const documents = documentsData?.data?.documents || [];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <nav className="flex items-center gap-2 text-sm text-muted-foreground mb-2">
            <button onClick={() => navigate("/dashboard")} className="hover:text-foreground">
              Dashboard
            </button>
            <span>/</span>
            <span className="font-medium">{ws?.name}</span>
          </nav>
          <h1 className="text-3xl font-bold tracking-tight">{ws?.name}</h1>
          {ws?.description && (
            <p className="text-muted-foreground mt-1">{ws.description}</p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Dialog open={uploadDialogOpen} onOpenChange={setUploadDialogOpen}>
            <DialogTrigger asChild>
              <Button>
                <Upload className="h-4 w-4 mr-2" />
                Upload Document
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Upload Document</DialogTitle>
                <DialogDescription>
                  Supported: PDF, DOCX, TXT, MD, CSV, XLSX (max 50MB)
                </DialogDescription>
              </DialogHeader>
              <div className="py-4">
                <Input
                  type="file"
                  id="file-upload"
                  onChange={handleFileSelect}
                  accept=".pdf,.docx,.txt,.md,.csv,.xlsx"
                  className="hidden"
                />
                <label
                  htmlFor="file-upload"
                  className="flex flex-col items-center justify-center p-8 border-2 border-dashed rounded-lg cursor-pointer hover:bg-accent transition-colors"
                >
                  <Upload className="h-12 w-12 text-muted-foreground mb-4" />
                  <p className="text-center">Drag &amp; drop or click to select</p>
                  <p className="text-sm text-muted-foreground">or</p>
                </label>
                {selectedFile && (
                  <div className="mt-4 p-3 bg-muted rounded-lg">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <FileText className="h-6 w-6 text-primary" />
                        <div>
                          <p className="font-medium truncate max-w-[200px]">
                            {selectedFile.name}
                          </p>
                          <p className="text-sm text-muted-foreground">
                            {(selectedFile.size / 1024 / 1024).toFixed(2)} MB
                          </p>
                        </div>
                      </div>
                      <button
                        onClick={() => setSelectedFile(null)}
                        className="text-muted-foreground hover:text-destructive"
                      >
                        <X className="h-5 w-5" />
                      </button>
                    </div>
                    {uploadProgress > 0 && (
                      <div className="mt-3">
                        <div className="h-2 bg-muted rounded-full overflow-hidden">
                          <div
                            className="h-full bg-primary transition-all"
                            style={{ width: `${uploadProgress}%` }}
                          />
                        </div>
                        <p className="text-sm text-muted-foreground mt-1">
                          {uploadProgress}%
                        </p>
                      </div>
                    )}
                  </div>
                )}
              </div>
              <DialogFooter>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    setUploadDialogOpen(false);
                    setSelectedFile(null);
                  }}
                >
                  Cancel
                </Button>
                <Button
                  onClick={handleUpload}
                  disabled={!selectedFile || uploadMutation.isPending}
                  loading={uploadMutation.isPending}
                >
                  Upload
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </div>

      {/* Stats */}
      <div className="grid gap-4 md:grid-cols-4">
        <StatCard
          title="Documents"
          value={ws?.document_count ?? 0}
          icon={FileText}
        />
        <StatCard
          title="Members"
          value={ws?.member_count ?? 0}
          icon={Settings}
        />
        <StatCard
          title="Created"
          value={
            ws?.created_at
              ? formatDistanceToNow(new Date(ws.created_at), { addSuffix: true })
              : "-"
          }
          icon={Settings}
        />
      </div>

      {/* Tabs for Documents, Search, Chat, Knowledge Graph */}
      <Tabs defaultValue="documents" className="space-y-4">
        <TabsList className="grid w-full grid-cols-4">
          <TabsTrigger value="documents">
            <FileText className="h-4 w-4 mr-2" />
            Documents
          </TabsTrigger>
          <TabsTrigger value="search">
            <Search className="h-4 w-4 mr-2" />
            Search
          </TabsTrigger>
          <TabsTrigger value="chat">
            <MessageSquare className="h-4 w-4 mr-2" />
            Chat
          </TabsTrigger>
          <TabsTrigger value="knowledge-graph">
            <Network className="h-4 w-4 mr-2" />
            Knowledge Graph
          </TabsTrigger>
        </TabsList>

        <TabsContent value="documents">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle>Documents</CardTitle>
                  <CardDescription>Manage your workspace documents</CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {docsLoading ? (
                <div className="flex items-center justify-center py-12">
                  <LoadingSpinner />
                </div>
              ) : documents.length === 0 ? (
                <div className="text-center py-12">
                  <FileText className="h-12 w-12 mx-auto text-muted-foreground/50 mb-4" />
                  <h3 className="text-lg font-medium mb-2">No documents yet</h3>
                  <p className="text-muted-foreground mb-6">
                    Upload your first document to get started
                  </p>
                  <Button onClick={() => setUploadDialogOpen(true)}>
                    <Upload className="h-4 w-4 mr-2" />
                    Upload Document
                  </Button>
                </div>
              ) : (
                <div className="space-y-3">
                  {documents.map((doc: Document) => (
                    <DocumentRow
                      key={doc.id}
                      document={doc}
                      onDelete={() => handleDelete(doc.id, doc.original_filename)}
                      onView={() => setViewDoc(doc)}
                    />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="search">
          <SearchTab workspaceId={workspaceId!} />
        </TabsContent>

        <TabsContent value="chat">
          <ChatPanel workspaceId={workspaceId!} />
        </TabsContent>

        <TabsContent value="knowledge-graph">
          <div className="flex justify-center p-8">
            <button
              onClick={() => navigate(`/workspace/${workspaceId}/knowledge-graph`)}
              className="inline-flex items-center gap-2 px-6 py-3 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors"
            >
              <Network className="h-5 w-5" />
              Open Knowledge Graph
            </button>
          </div>
        </TabsContent>
      </Tabs>

      {/* Document detail dialog */}
      {viewDoc && (
        <Dialog open={!!viewDoc} onOpenChange={() => setViewDoc(null)}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <FileText className="h-5 w-5 text-primary" />
                {viewDoc.original_filename}
              </DialogTitle>
              <DialogDescription>Document details</DialogDescription>
            </DialogHeader>
            <div className="py-2 space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-x-4 gap-y-2">
                <span className="text-muted-foreground">Type</span>
                <span className="font-medium uppercase">{viewDoc.file_type}</span>
                <span className="text-muted-foreground">Size</span>
                <span className="font-medium">
                  {(viewDoc.file_size / 1024).toFixed(1)} KB
                </span>
                <span className="text-muted-foreground">Status</span>
                <span className="font-medium capitalize">{viewDoc.status}</span>
                <span className="text-muted-foreground">Chunks</span>
                <span className="font-medium">{viewDoc.chunk_count}</span>
                <span className="text-muted-foreground">Uploaded</span>
                <span className="font-medium">
                  {format(new Date(viewDoc.created_at), "PPpp")}
                </span>
                {viewDoc.processed_at && (
                  <>
                    <span className="text-muted-foreground">Processed</span>
                    <span className="font-medium">
                      {format(new Date(viewDoc.processed_at), "PPpp")}
                    </span>
                  </>
                )}
                {viewDoc.error_message && (
                  <>
                    <span className="text-muted-foreground">Error</span>
                    <span className="text-destructive">{viewDoc.error_message}</span>
                  </>
                )}
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setViewDoc(null)}>
                Close
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}