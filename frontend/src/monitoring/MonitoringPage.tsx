import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  PlugZap,
  RefreshCw,
  Server,
  Settings,
  Unplug,
} from "lucide-react";
import { formatApiErrorDetail, getToken } from "../services/api";
import { ConfirmDialog, GlassModal, useToast } from "../components/glass";
import type { User } from "../types";

interface MonitoringPageProps {
  user: User;
}

export function MonitoringPage({ user }: MonitoringPageProps) {
  const { pushToast } = useToast();
  const [config, setConfig] = useState<any>(null);
  const [dash, setDash] = useState<any>(null);
  const [hosts, setHosts] = useState<any[]>([]);
  const [problems, setProblems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Config modal state
  const [configOpen, setConfigOpen] = useState(false);
  const [serverUrl, setServerUrl] = useState("");
  const [apiToken, setApiToken] = useState("");
  const [verifyTls, setVerifyTls] = useState(true);
  const [disconnectOpen, setDisconnectOpen] = useState(false);

  const isAdmin = user.role === "administrator";
  const canOperate = isAdmin || user.role === "operator";

  const apiFetch = async (url: string, opts: RequestInit = {}) => {
    const token = getToken();
    const res = await fetch(url, {
      ...opts,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(formatApiErrorDetail(err, res.statusText || "Request failed"));
    }
    if (res.status === 204) return null;
    return res.json();
  };

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [c, d, h, p] = await Promise.all([
        apiFetch("/api/zabbix/config"),
        apiFetch("/api/zabbix/dashboard"),
        apiFetch("/api/zabbix/hosts"),
        apiFetch("/api/zabbix/problems"),
      ]);
      setConfig(c);
      setDash(d);
      setHosts(h);
      setProblems(p);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Zabbix data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const runAction = async (key: string, fn: () => Promise<void>) => {
    setBusyAction(key);
    setError(null);
    try {
      await fn();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Operation failed";
      setError(msg);
      pushToast(msg, "error");
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-blue-500/15 border border-blue-500/30 text-blue-700 dark:text-blue-400">
            <Activity size={20} />
          </div>
          <div>
            <h1 className="text-lg font-bold text-nx-text">Zabbix Infrastructure Monitoring</h1>
            <p className="text-xs text-nx-muted">
              {config?.is_connected
                ? `Connected to ${config.server_url} (API v${config.api_version || "unknown"})`
                : config?.configured
                  ? `Configured (${config.server_url}) — click Test Connection to verify.`
                  : "Zabbix not connected — configure server URL and API token."}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-nx-chip text-nx-secondary text-xs border border-nx cursor-pointer"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Refresh
          </button>
          {canOperate && config?.configured && (
            <>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() =>
                  runAction("test", async () => {
                    const r = await apiFetch("/api/zabbix/test", { method: "POST" });
                    pushToast(
                      r?.connected
                        ? `Zabbix connected (v${r.api_version || "?"})`
                        : r?.error || "Zabbix test failed",
                      r?.connected ? "success" : "error"
                    );
                    await loadAll();
                  })
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-nx-chip text-nx-text text-xs border border-nx disabled:opacity-50 cursor-pointer"
              >
                <PlugZap size={13} /> {busyAction === "test" ? "Testing..." : "Test"}
              </button>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() =>
                  runAction("sync", async () => {
                    const [hr, pr] = await Promise.all([
                      apiFetch("/api/zabbix/hosts/sync", { method: "POST" }),
                      apiFetch("/api/zabbix/problems/sync", { method: "POST" }),
                    ]);
                    pushToast(`Synced ${hr?.synced ?? 0} hosts and ${pr?.synced ?? 0} problems`, "success");
                    await loadAll();
                  })
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-nx-chip text-nx-text text-xs border border-nx disabled:opacity-50 cursor-pointer"
              >
                <RefreshCw size={13} className={busyAction === "sync" ? "animate-spin" : ""} />
                {busyAction === "sync" ? "Syncing..." : "Sync Now"}
              </button>
            </>
          )}
          {isAdmin && (
            <>
              <button
                type="button"
                onClick={() => {
                  setServerUrl(config?.server_url || "");
                  setApiToken("");
                  setVerifyTls(config?.verify_tls ?? true);
                  setConfigOpen(true);
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium cursor-pointer"
              >
                <Settings size={13} /> Configure Zabbix
              </button>
              {config?.configured && (
                <button
                  type="button"
                  onClick={() => setDisconnectOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg nx-badge-error border text-xs font-medium cursor-pointer"
                >
                  <Unplug size={13} /> Disconnect
                </button>
              )}
            </>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="nx-badge-error p-3 rounded-xl border text-xs">
          {error}
        </div>
      )}

      {dash && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-4 rounded-xl bg-nx-surface border border-nx">
            <div className="text-[11px] text-nx-muted">Monitored Hosts</div>
            <div className="text-xl font-bold text-nx-text mt-1">{dash.total_monitored_hosts}</div>
          </div>
          <div className="p-4 rounded-xl bg-nx-surface border border-emerald-500/20">
            <div className="text-[11px] text-nx-muted">Available</div>
            <div className="text-xl font-bold text-emerald-700 dark:text-emerald-400 mt-1">{dash.available_hosts}</div>
          </div>
          <div className="p-4 rounded-xl bg-nx-surface border border-rose-500/20">
            <div className="text-[11px] text-nx-muted">Unavailable</div>
            <div className="text-xl font-bold text-rose-700 dark:text-rose-400 mt-1">{dash.unavailable_hosts}</div>
          </div>
          <div className="p-4 rounded-xl bg-nx-surface border border-amber-500/20">
            <div className="text-[11px] text-nx-muted">Active Problems</div>
            <div className="text-xl font-bold text-amber-700 dark:text-amber-400 mt-1">{dash.active_problems}</div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-4 rounded-xl bg-nx-surface border border-nx space-y-3">
          <h3 className="text-xs font-semibold text-nx-text flex items-center gap-1.5">
            <Server size={14} className="text-blue-700 dark:text-blue-400" /> Synchronized Zabbix Hosts ({hosts.length})
          </h3>
          {hosts.length === 0 ? (
            <div className="py-6 text-center text-xs text-nx-muted">
              {loading ? "Loading Zabbix hosts..." : "No Zabbix hosts synchronized yet."}
            </div>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {hosts.map((h) => (
                <div key={h.id} className="p-2.5 rounded-lg bg-nx-subtle border border-nx flex justify-between text-xs">
                  <div>
                    <div className="font-semibold text-nx-text">{h.zabbix_host_name}</div>
                    <div className="text-[11px] text-nx-muted">
                      ID: {h.zabbix_host_id} • Mapped Inv ID: {h.inventory_host_id || "Unmatched"}
                    </div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded border text-[10px] self-start ${
                      h.availability === "available" ? "nx-badge-success" : "nx-badge-error"
                    }`}
                  >
                    {h.availability}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="p-4 rounded-xl bg-nx-surface border border-nx space-y-3">
          <h3 className="text-xs font-semibold text-nx-text flex items-center gap-1.5">
            <AlertTriangle size={14} className="text-amber-700 dark:text-amber-400" /> Active Problems ({problems.length})
          </h3>
          {problems.length === 0 ? (
            <div className="py-6 text-center text-xs text-nx-muted">
              {loading ? "Loading Zabbix problems..." : "No active Zabbix problems."}
            </div>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {problems.map((p) => (
                <div key={p.id} className="p-2.5 rounded-lg bg-nx-subtle border border-nx flex justify-between items-center gap-2 text-xs">
                  <div className="min-w-0">
                    <div className="font-semibold text-nx-text truncate">{p.problem_name}</div>
                    <div className="text-[11px] text-nx-muted">
                      Host: {p.hostname} • Severity: {p.severity} • Status: {p.status} •{" "}
                      {p.acknowledged ? "Acknowledged" : "Unacknowledged"}
                    </div>
                  </div>
                  {canOperate && !p.acknowledged && (
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() =>
                        runAction(`ack-${p.id}`, async () => {
                          await apiFetch(`/api/zabbix/problems/${p.id}/acknowledge`, {
                            method: "POST",
                            body: JSON.stringify({ message: "Acknowledged via NexusOps" }),
                          });
                          pushToast("Problem acknowledged", "success");
                          await loadAll();
                        })
                      }
                      className="nx-badge-warn px-2.5 py-1 rounded border text-[11px] shrink-0 cursor-pointer"
                    >
                      Ack
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Secure Zabbix Configuration Modal (masked API token) */}
      <GlassModal
        open={configOpen}
        title="Configure Zabbix Integration"
        description="API token is encrypted with Fernet at rest and never returned to the browser."
        onClose={() => {
          setConfigOpen(false);
          setApiToken("");
        }}
        maxWidth="max-w-md"
        footer={
          <>
            <button
              type="button"
              onClick={() => {
                setConfigOpen(false);
                setApiToken("");
              }}
              className="px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!serverUrl.trim() || !apiToken.trim() || busyAction === "save"}
              onClick={() =>
                runAction("save", async () => {
                  await apiFetch("/api/zabbix/config", {
                    method: "POST",
                    body: JSON.stringify({
                      server_url: serverUrl.trim(),
                      api_token: apiToken.trim(),
                      verify_tls: verifyTls,
                    }),
                  });
                  setConfigOpen(false);
                  setApiToken("");
                  pushToast("Zabbix configuration saved", "success");
                  await loadAll();
                })
              }
              className="glass-pill-active px-3.5 py-1.5 rounded-xl text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
            >
              {busyAction === "save" ? "Saving..." : "Save Configuration"}
            </button>
          </>
        }
      >
        <div className="space-y-3">
          <div>
            <label htmlFor="zbx-url" className="block text-xs font-medium text-nx-secondary mb-1">
              Server URL
            </label>
            <input
              id="zbx-url"
              type="url"
              value={serverUrl}
              onChange={(e) => setServerUrl(e.target.value)}
              placeholder="https://zabbix.company.lan"
              className="glass-input w-full rounded-xl px-3 py-2 text-xs"
              autoFocus
            />
          </div>
          <div>
            <label htmlFor="zbx-token" className="block text-xs font-medium text-nx-secondary mb-1">
              API Token
            </label>
            <input
              id="zbx-token"
              type="password"
              autoComplete="new-password"
              value={apiToken}
              onChange={(e) => setApiToken(e.target.value)}
              placeholder="Enter Zabbix API token"
              className="glass-input w-full rounded-xl px-3 py-2 text-xs"
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-nx-secondary cursor-pointer">
            <input
              type="checkbox"
              checked={verifyTls}
              onChange={(e) => setVerifyTls(e.target.checked)}
              className="rounded border-nx accent-blue-600"
            />
            Verify TLS certificates
          </label>
        </div>
      </GlassModal>

      <ConfirmDialog
        open={disconnectOpen}
        title="Disconnect Zabbix?"
        message="Remove the stored Zabbix server URL and encrypted API token from NexusOps?"
        confirmLabel="Disconnect"
        danger
        onCancel={() => setDisconnectOpen(false)}
        onConfirm={() => {
          setDisconnectOpen(false);
          runAction("disconnect", async () => {
            await apiFetch("/api/zabbix/config", { method: "DELETE" });
            pushToast("Zabbix disconnected", "info");
            await loadAll();
          });
        }}
      />
    </div>
  );
}
