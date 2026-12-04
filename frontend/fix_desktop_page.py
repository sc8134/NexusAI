with open('src/pages/DesktopDetailPage.tsx', 'r') as f:
    content = f.read()

old_section = '''        {/* Stats Tab */}
        <TabsContent value="stats">
          <Card>
            <CardHeader>
              <CardTitle>Sync Statistics</CardTitle>
              <CardDescription>Overview of sync performance</CardDescription>
            </CardHeader>
            <CardContent>
              {!stats ? (
                <div className="text-center py-12 text-muted-foreground">
                  No statistics available yet. Start syncing to see statistics.
                </div>
              ) : (
                <div>
                  <div className="space-y-6">
                    <div className="grid gap-4 md:grid-cols-4">
                      <StatCard title="Total Items" value={stats.total_items} icon={FileText} />
                      <StatCard title="Synced" value={stats.synced} icon={CheckCircle} color="text-green-600" />
                      <StatCard title="Pending" value={stats.pending} icon={Clock} color="text-gray-600" />
                      <StatCard title="Conflicts" value={stats.conflicts} icon={AlertCircle} color="text-orange-600" />
                    </div>
                    <div className="grid gap-4 md:grid-cols-4">
                      <StatCard title="Errors" value={stats.errors} icon={XCircle} color="text-red-600" />
                      <StatCard title="Total Size" value={(stats.total_size / 1024 / 1024).toFixed(1) + ' MB'} icon={Download} />
                      <StatCard title="Last Sync" value={stats.last_sync ? formatDistanceToNow(new Date(stats.last_sync), { addSuffix: true }) : 'Never'} icon={Clock} />
                    </div>
                    <div className="border-t pt-6">
                      <h3 className="font-medium mb-4">Sync Health</h3>
                      <div className="flex items-center gap-4">
                        <div className="flex-1">
                          <div className="flex items-center justify-between text-sm mb-1">
                            <span>Success Rate</span>
                            <span className="font-medium">
                              {stats.total_items > 0 ? ((stats.synced / stats.total_items) * 100).toFixed(1) : 100}%
                            </span>
                          </div>
                          <div className="h-2 bg-muted rounded-full overflow-hidden">
                            <div className="h-full bg-green-500" style={{ width: `${stats.total_items > 0 ? (stats.synced / stats.total_items) * 100 : 100}%` }} />
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </CardContent>
            </Card>
          </TabsContent>'''

new_section = '''        {/* Stats Tab */}
        <TabsContent value="stats">
          {!stats ? (
            <Card>
              <CardHeader>
                <CardTitle>Sync Statistics</CardTitle>
                <CardDescription>Overview of sync performance</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-center py-12 text-muted-foreground">
                  No statistics available yet. Start syncing to see statistics.
                </div>
              </CardContent>
            </Card>
          ) : (
            <Card>
              <CardHeader>
                <CardTitle>Sync Statistics</CardTitle>
                <CardDescription>Overview of sync performance</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="space-y-6">
                  <div className="grid gap-4 md:grid-cols-4">
                    <StatCard title="Total Items" value={stats.total_items} icon={FileText} />
                    <StatCard title="Synced" value={stats.synced} icon={CheckCircle} color="text-green-600" />
                    <StatCard title="Pending" value={stats.pending} icon={Clock} color="text-gray-600" />
                    <StatCard title="Conflicts" value={stats.conflicts} icon={AlertCircle} color="text-orange-600" />
                  </div>
                  <div className="grid gap-4 md:grid-cols-4">
                    <StatCard title="Errors" value={stats.errors} icon={XCircle} color="text-red-600" />
                    <StatCard title="Total Size" value={(stats.total_size / 1024 / 1024).toFixed(1) + ' MB'} icon={Download} />
                    <StatCard title="Last Sync" value={stats.last_sync ? formatDistanceToNow(new Date(stats.last_sync), { addSuffix: true }) : 'Never'} icon={Clock} />
                  </div>
                  <div className="border-t pt-6">
                    <h3 className="font-medium mb-4">Sync Health</h3>
                    <div className="flex items-center gap-4">
                      <div className="flex-1">
                        <div className="flex items-center justify-between text-sm mb-1">
                          <span>Success Rate</span>
                          <span className="font-medium">
                            {stats.total_items > 0 ? ((stats.synced / stats.total_items) * 100).toFixed(1) : 100}%
                          </span>
                        </div>
                        <div className="h-2 bg-muted rounded-full overflow-hidden">
                          <div className="h-full bg-green-500" style={{ width: `${stats.total_items > 0 ? (stats.synced / stats.total_items) * 100 : 100}%` }} />
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          )}
          </TabsContent>'''

new_content = content.replace(old_section, new_section)

with open('src/pages/DesktopDetailPage.tsx', 'w') as f:
    f.write(new_content)

print('File updated successfully')