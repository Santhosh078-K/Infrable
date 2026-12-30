import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Download,
  Play,
  Plus,
  RefreshCw,
  Search,
  Server,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wrench,
  XCircle,
} from "lucide-react";
import { downloadAuthenticatedBlob, formatApiErrorDetail, getToken } from "../services/api";
import {
  ConfirmDialog,
  GlassCard,
  GlassMetricCard,
  GlassModal,
  StatusIndicator,
  useToast,
} from "../components/glass";
import type { User } from "../types";

interface DashboardMetrics {
  monitored_hosts: number;
  active_incidents: number;
  critical_incidents: number;
  investigating_incidents: number;
  pending_approvals: number;
  remediation_executions: number;
  recovered_incidents: number;
  failed_remediations: number;
  avg_resolution_seconds: number;
  zabbix_configured: boolean;
}

interface IncidentItem {
  id: number;
  incident_key: string;
  correlation_key: string;
  title: string;
  category: string;
  severity: string;
  status: string;
  source: string;
  zabbix_event_id: string | null;
  host_id: number | null;
  hostname: string;
  summary: string | null;
  acknowledged_at: string | null;
  detected_at: string | null;
  resolved_at: string | null;
  resolution_seconds: number | null;
}

async function autoApi<T>(url: string, opts: RequestInit = {}): Promise<T> {
  const token = getToken();
  const res = await fetch(url, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(opts.headers as Record<string, string>),
    },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(formatApiErrorDetail(err, res.statusText || "Request failed"));
  }
  return res.json() as Promise<T>;
}

export function AutonomousOpsPage({ user }: { user: User }) {
  const { pushToast } = useToast();
  const isAdmin = user.role === "administrator";
  const canOperate = isAdmin || user.role === "operator";

  const [dash, setDash] = useState<DashboardMetrics | null>(null);
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [search, setSearch] = useState("");

  // Ingest / Alert Modal
  const [ingestOpen, setIngestOpen] = useState(false);
  const [alertHost, setAlertHost] = useState("");
  const [alertTitle, setAlertTitle] = useState("");
  const [alertSeverity, setAlertSeverity] = useState("high");

  // Confirmations
  const [approveTarget, setApproveTarget] = useState<number | null>(null);
  const [executeTarget, setExecuteTarget] = useState<number | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const qs = new URLSearchParams();
      if (statusFilter) qs.set("status", statusFilter);
      if (severityFilter) qs.set("severity", severityFilter);
      if (search.trim()) qs.set("search", search.trim());
      const [d, list] = await Promise.all([
        autoApi<DashboardMetrics>("/api/autonomous-ops/dashboard"),
        autoApi<IncidentItem[]>(`/api/autonomous-ops/incidents?${qs.toString()}`),
      ]);
      setDash(d);
      setIncidents(list);
      setSelectedId((prev) => prev ?? (list[0]?.id ?? null));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load Autonomous Operations");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, severityFilter, search]);

  const loadDetail = useCallback(async (id: number) => {
    try {
      const d = await autoApi<any>(`/api/autonomous-ops/incidents/${id}`);
      setDetail(d);
    } catch (e) {
      pushToast(e instanceof Error ? e.message : "Failed to load incident detail", "error");
    }
  }, [pushToast]);

  useEffect(() => {
    loadAll();
    const id = window.setInterval(loadAll, 10000);
    return () => window.clearInterval(id);
  }, [loadAll]);

  useEffect(() => {
    if (selectedId) loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  const runStep = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    try {
      await fn();
      await loadAll();
      if (selectedId) await loadDetail(selectedId);
    } catch (e) {
      pushToast(e instanceof Error ? e.message : "Action failed", "error");
    } finally {
      setBusy(null);
    }
  };

  const inc: IncidentItem | null = detail?.incident || null;
  const pendingApproval = detail?.approvals?.find((a: any) => a.status === "pending") || null;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-xl bg-sky-500/15 border border-sky-500/30 flex items-center justify-center text-sky-600 dark:text-sky-300">
            <ShieldAlert size={20} />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-nx-text">
              Autonomous Operations Engine
            </h1>
            <p className="text-xs text-nx-muted">
              AI recommends → NexusOps validates &amp; authorizes → Ansible executes → Zabbix verifies.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary hover:text-nx-text cursor-pointer"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Refresh
          </button>
          <button
            type="button"
            onClick={() => downloadAuthenticatedBlob("/api/autonomous-ops/reports/export/csv", "nexusops_incidents.csv")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary hover:text-nx-text cursor-pointer"
          >
            <Download size={13} /> CSV
          </button>
          <button
            type="button"
            onClick={() => downloadAuthenticatedBlob("/api/autonomous-ops/reports/export/pdf", "nexusops_incidents.pdf")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary hover:text-nx-text cursor-pointer"
          >
            <Download size={13} /> PDF
          </button>
          {canOperate && (
            <>
              <button
                type="button"
                disabled={busy !== null}
                onClick={() =>
                  runStep("sync-zabbix", async () => {
                    const r = await autoApi<{ created: number; correlated: number }>(
                      "/api/autonomous-ops/incidents/ingest-zabbix",
                      { method: "POST" }
                    );
                    pushToast(`Ingested ${r.created} new, ${r.correlated} correlated`, "success");
                  })
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-text cursor-pointer"
              >
                <Activity size={13} /> Sync Zabbix Alerts
              </button>
              <button
                type="button"
                onClick={() => setIngestOpen(true)}
                className="glass-pill-active inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-medium text-white cursor-pointer"
              >
                <Plus size={13} /> Report Incident
              </button>
            </>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="nx-badge-error p-3 rounded-xl border text-xs">
          {error}
        </div>
      )}

      {/* Live Dashboard Metrics */}
      {dash && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          <GlassMetricCard label="Monitored Hosts" value={dash.monitored_hosts} icon={Server} accent="blue" />
          <GlassMetricCard label="Active Incidents" value={dash.active_incidents} icon={AlertTriangle} accent="amber" />
          <GlassMetricCard label="Critical Incidents" value={dash.critical_incidents} icon={ShieldAlert} accent="rose" />
          <GlassMetricCard label="Pending Approvals" value={dash.pending_approvals} icon={ShieldCheck} accent="violet" />
          <GlassMetricCard
            label="Recovered / Avg"
            value={`${dash.recovered_incidents} (${dash.avg_resolution_seconds}s)`}
            icon={CheckCircle2}
            accent="emerald"
          />
        </div>
      )}

      {/* Master-Detail Incident Operations Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left: Incident List & Filters */}
        <GlassCard className="lg:col-span-5 space-y-3">
          <div className="flex flex-wrap gap-2">
            <div className="relative flex-1 min-w-[140px]">
              <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-nx-subtle-text" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search incidents..."
                aria-label="Search incidents"
                className="glass-input w-full pl-8 pr-2.5 py-1.5 rounded-xl text-xs"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by status"
              className="glass-input rounded-xl px-2.5 py-1.5 text-xs"
            >
              <option value="">All Statuses</option>
              <option value="DETECTED">DETECTED</option>
              <option value="INVESTIGATING">INVESTIGATING</option>
              <option value="PENDING_APPROVAL">PENDING_APPROVAL</option>
              <option value="APPROVED">APPROVED</option>
              <option value="EXECUTING">EXECUTING</option>
              <option value="VERIFYING">VERIFYING</option>
              <option value="RESOLVED">RESOLVED</option>
              <option value="ESCALATED">ESCALATED</option>
            </select>
            <select
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              aria-label="Filter by severity"
              className="glass-input rounded-xl px-2.5 py-1.5 text-xs"
            >
              <option value="">All Severities</option>
              <option value="disaster">Disaster</option>
              <option value="high">High</option>
              <option value="average">Average</option>
              <option value="warning">Warning</option>
            </select>
          </div>

          <div className="space-y-2 max-h-[540px] overflow-y-auto">
            {incidents.length === 0 ? (
              <div className="py-10 text-center text-xs text-nx-muted">
                {loading ? "Loading incidents..." : "No incidents detected."}
              </div>
            ) : (
              incidents.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setSelectedId(item.id)}
                  className={`w-full text-left p-3 rounded-xl border transition-colors cursor-pointer ${
                    selectedId === item.id
                      ? "bg-sky-500/12 border-sky-500/35"
                      : "bg-nx-subtle border-nx hover:bg-nx-hover"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-semibold text-sky-600 dark:text-sky-400">
                      {item.incident_key}
                    </span>
                    <StatusIndicator
                      status={
                        item.status === "RESOLVED"
                          ? "online"
                          : item.status === "FAILED" || item.status === "ESCALATED"
                            ? "error"
                            : item.status === "EXECUTING" || item.status === "VERIFYING"
                              ? "running"
                              : "warning"
                      }
                      label={item.status}
                    />
                  </div>
                  <div className="text-xs font-semibold text-nx-text mt-1 truncate">{item.title}</div>
                  <div className="text-[11px] text-nx-muted mt-0.5">
                    {item.hostname} · {item.category} · {item.severity}
                  </div>
                </button>
              ))
            )}
          </div>
        </GlassCard>

        {/* Right: Selected Incident Lifecycle Workspace */}
        <GlassCard className="lg:col-span-7 space-y-4">
          {!inc ? (
            <div className="py-16 text-center text-xs text-nx-muted">
              Select an incident to inspect investigation evidence, recommendations, approvals, and recovery verification.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-nx">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-bold text-sky-600 dark:text-sky-400">
                      {inc.incident_key}
                    </span>
                    <span className="text-xs px-2 py-0.5 rounded bg-nx-chip border border-nx text-nx-secondary">
                      {inc.status}
                    </span>
                  </div>
                  <h2 className="text-base font-semibold text-nx-text mt-1">{inc.title}</h2>
                  <p className="text-xs text-nx-muted">
                    Host: <strong className="text-nx-text">{inc.hostname}</strong> · Category: {inc.category} · Source: {inc.source}
                  </p>
                </div>

                {canOperate && (
                  <div className="flex flex-wrap gap-2">
                    {!inc.acknowledged_at && (
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() =>
                          runStep("ack", async () => {
                            await autoApi(`/api/autonomous-ops/incidents/${inc.id}/acknowledge`, { method: "POST" });
                            pushToast("Incident acknowledged", "success");
                          })
                        }
                        className="px-2.5 py-1.5 rounded-lg bg-nx-chip border border-nx text-xs text-nx-text cursor-pointer"
                      >
                        Acknowledge
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() =>
                        runStep("inv", async () => {
                          await autoApi(`/api/autonomous-ops/incidents/${inc.id}/investigate`, { method: "POST" });
                          pushToast("AI investigation completed", "success");
                        })
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 text-white text-xs cursor-pointer"
                    >
                      <Sparkles size={12} /> {busy === "inv" ? "Investigating..." : "Investigate"}
                    </button>
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() =>
                        runStep("rec", async () => {
                          await autoApi(`/api/autonomous-ops/incidents/${inc.id}/recommend`, {
                            method: "POST",
                            body: JSON.stringify({ request_approval: true }),
                          });
                          pushToast("Recommendation generated", "success");
                        })
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs cursor-pointer"
                    >
                      <Wrench size={12} /> Recommend
                    </button>
                    {isAdmin && inc.status === "APPROVED" && (
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() => setExecuteTarget(inc.id)}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs cursor-pointer"
                      >
                        <Play size={12} /> Execute Ansible
                      </button>
                    )}
                    {(inc.status === "EXECUTING" || inc.status === "VERIFYING") && (
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() =>
                          runStep("verify", async () => {
                            const v = await autoApi<{ status: string; detail: string }>(
                              `/api/autonomous-ops/incidents/${inc.id}/verify`,
                              { method: "POST", body: JSON.stringify({}) }
                            );
                            pushToast(`Verification: ${v.status}`, v.status === "recovered" ? "success" : "error");
                          })
                        }
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs cursor-pointer"
                      >
                        <ShieldCheck size={12} /> Verify Zabbix Recovery
                      </button>
                    )}
                  </div>
                )}
              </div>

              {/* Investigation Findings */}
              {detail?.investigations?.length > 0 && (
                <div className="p-3 rounded-xl bg-nx-subtle border border-nx space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-nx-text">AI Investigation</span>
                    <span className="text-[11px] text-nx-muted">
                      Confidence: {Math.round((detail.investigations[0].confidence || 0) * 100)}%
                    </span>
                  </div>
                  {detail.investigations[0].incomplete_reason && (
                    <div className="nx-badge-warn p-2 rounded-lg border text-[11px]">
                      Incomplete evidence: {detail.investigations[0].incomplete_reason}
                    </div>
                  )}
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-nx-muted mb-1">Confirmed Facts</div>
                    <ul className="list-disc list-inside space-y-0.5 text-nx-secondary">
                      {(detail.investigations[0].confirmed_facts || []).map((f: string, idx: number) => (
                        <li key={idx}>{f}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-nx-muted mb-1">Root-Cause Hypotheses</div>
                    <ul className="list-disc list-inside space-y-0.5 text-nx-secondary">
                      {(detail.investigations[0].hypotheses || []).map((h: string, idx: number) => (
                        <li key={idx}>{h}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}

              {/* Recommendation & Approval Gate */}
              {detail?.recommendations?.length > 0 && (
                <div className="p-3 rounded-xl bg-nx-subtle border border-nx space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-nx-text">Remediation Recommendation</span>
                    <span className="font-mono text-[10px] text-nx-subtle-text">
                      hash:{detail.recommendations[0].parameters_hash.slice(0, 12)}
                    </span>
                  </div>
                  <div className="text-nx-secondary">{detail.recommendations[0].proposed_action}</div>
                  <div className="text-[11px] text-nx-muted">
                    <strong>Risk:</strong> {detail.recommendations[0].risk_level} · <strong>Rollback:</strong>{" "}
                    {detail.recommendations[0].rollback_strategy}
                  </div>
                  {isAdmin && pendingApproval && (
                    <div className="pt-2 flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setApproveTarget(pendingApproval.id)}
                        className="nx-badge-success px-3 py-1.5 rounded-lg border text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                      >
                        <CheckCircle2 size={13} /> Approve Remediation
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          runStep("reject", async () => {
                            await autoApi(`/api/autonomous-ops/approvals/${pendingApproval.id}/reject`, {
                              method: "POST",
                              body: JSON.stringify({ decision_note: "Rejected by administrator" }),
                            });
                            pushToast("Remediation rejected", "info");
                          })
                        }
                        className="nx-badge-error px-3 py-1.5 rounded-lg border text-xs font-medium inline-flex items-center gap-1 cursor-pointer"
                      >
                        <XCircle size={13} /> Reject
                      </button>
                    </div>
                  )}
                </div>
              )}

              {/* Verification & Event History */}
              {detail?.verifications?.length > 0 && (
                <div className="p-3 rounded-xl bg-nx-subtle border border-nx text-xs space-y-1">
                  <div className="font-semibold text-nx-text">
                    Recovery Verification: {detail.verifications[0].status.toUpperCase()}
                  </div>
                  <div className="text-nx-secondary">{detail.verifications[0].zabbix_check_detail}</div>
                </div>
              )}

              <div className="space-y-1.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-nx-muted flex items-center gap-1">
                  <Clock size={11} /> Immutable Incident Timeline ({detail?.events?.length || 0})
                </div>
                <div className="space-y-1 max-h-44 overflow-y-auto">
                  {(detail?.events || []).map((ev: any) => (
                    <div key={ev.id} className="text-[11px] p-2 rounded-lg bg-nx-subtle border border-nx flex justify-between gap-2">
                      <span className="text-nx-secondary">{ev.message}</span>
                      <span className="font-mono text-[10px] text-nx-subtle-text shrink-0">{ev.event_type}</span>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </GlassCard>
      </div>

      {/* Report / Ingest Incident Modal */}
      <GlassModal
        open={ingestOpen}
        title="Report / Ingest Infrastructure Incident"
        description="Creates or correlates an incident using Zabbix correlation rules."
        onClose={() => setIngestOpen(false)}
        maxWidth="max-w-md"
        footer={
          <>
            <button type="button" onClick={() => setIngestOpen(false)} className="px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary cursor-pointer">
              Cancel
            </button>
            <button
              type="button"
              disabled={!alertHost.trim() || !alertTitle.trim() || busy !== null}
              onClick={() =>
                runStep("ingest", async () => {
                  await autoApi("/api/autonomous-ops/incidents/ingest-zabbix", {
                    method: "POST",
                    body: JSON.stringify({
                      hostname: alertHost.trim(),
                      title: alertTitle.trim(),
                      severity: alertSeverity,
                    }),
                  });
                  setIngestOpen(false);
                  setAlertHost("");
                  setAlertTitle("");
                  pushToast("Incident ingested", "success");
                })
              }
              className="glass-pill-active px-3.5 py-1.5 rounded-xl text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
            >
              Ingest Incident
            </button>
          </>
        }
      >
        <div className="space-y-3">
          <div>
            <label htmlFor="inc-host" className="block text-xs font-medium text-nx-secondary mb-1">Hostname</label>
            <input id="inc-host" type="text" value={alertHost} onChange={(e) => setAlertHost(e.target.value)} placeholder="e.g. prod-linux-01" className="glass-input w-full rounded-xl px-3 py-2 text-xs" autoFocus />
          </div>
          <div>
            <label htmlFor="inc-title" className="block text-xs font-medium text-nx-secondary mb-1">Alert Title</label>
            <input id="inc-title" type="text" value={alertTitle} onChange={(e) => setAlertTitle(e.target.value)} placeholder="e.g. Linux disk usage above 95% on /var" className="glass-input w-full rounded-xl px-3 py-2 text-xs" />
          </div>
          <div>
            <label htmlFor="inc-sev" className="block text-xs font-medium text-nx-secondary mb-1">Severity</label>
            <select id="inc-sev" value={alertSeverity} onChange={(e) => setAlertSeverity(e.target.value)} className="glass-input w-full rounded-xl px-3 py-2 text-xs">
              <option value="warning">Warning</option>
              <option value="average">Average</option>
              <option value="high">High</option>
              <option value="disaster">Disaster</option>
            </select>
          </div>
        </div>
      </GlassModal>

      <ConfirmDialog
        open={approveTarget !== null}
        title="Approve Remediation?"
        message="This authorizes Ansible execution of the validated playbook against the target host. Parameters are locked by SHA-256 hash."
        confirmLabel="Approve"
        onCancel={() => setApproveTarget(null)}
        onConfirm={() => {
          const aid = approveTarget;
          setApproveTarget(null);
          if (aid !== null) {
            runStep("approve", async () => {
              await autoApi(`/api/autonomous-ops/approvals/${aid}/approve`, {
                method: "POST",
                body: JSON.stringify({ decision_note: "Approved in Autonomous Operations" }),
              });
              pushToast("Remediation approved", "success");
            });
          }
        }}
      />

      <ConfirmDialog
        open={executeTarget !== null}
        title="Execute Approved Remediation?"
        message="NexusOps will revalidate the approval hash, target host, and playbook before launching Ansible."
        confirmLabel="Execute Now"
        danger
        onCancel={() => setExecuteTarget(null)}
        onConfirm={() => {
          const iid = executeTarget;
          setExecuteTarget(null);
          if (iid !== null) {
            runStep("exec", async () => {
              const r = await autoApi<{ job_id: number }>(`/api/autonomous-ops/incidents/${iid}/execute`, {
                method: "POST",
              });
              pushToast(`Dispatched Ansible Job #${r.job_id}`, "success");
            });
          }
        }}
      />
    </div>
  );
}
