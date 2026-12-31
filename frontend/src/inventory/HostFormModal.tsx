import { useState, type FormEvent } from "react";
import { X } from "lucide-react";
import { createHost, updateHost, type HostPayload } from "../services/api";
import type { InventoryGroup, InventoryHost } from "../types";

interface HostFormModalProps {
  host?: InventoryHost | null;
  groups: InventoryGroup[];
  onClose: () => void;
  onSaved: () => void;
}

const OS_OPTIONS = [
  "Ubuntu",
  "Debian",
  "Kali Linux",
  "Rocky Linux",
  "AlmaLinux",
  "Red Hat Enterprise Linux",
  "CentOS",
  "Windows 10",
  "Windows 11",
  "Windows Server",
  "Linux",
];

export function HostFormModal({ host, groups, onClose, onSaved }: HostFormModalProps) {
  const isEdit = Boolean(host);
  const [hostname, setHostname] = useState(host?.hostname || "");
  const [ipAddress, setIpAddress] = useState(host?.ip_address || "");
  const [connectionType, setConnectionType] = useState<"ssh" | "winrm">(
    (host?.connection_type as "ssh" | "winrm") || "ssh"
  );
  const [port, setPort] = useState<string>(
    host?.ansible_port ? String(host.ansible_port) : connectionType === "winrm" ? "5985" : "22"
  );
  const [ansibleUser, setAnsibleUser] = useState(host?.ansible_user || "");
  const [operatingSystem, setOperatingSystem] = useState(host?.operating_system || "Ubuntu");
  const [osVersion, setOsVersion] = useState(host?.os_version || "");
  const [groupId, setGroupId] = useState<number | "">("");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleConnChange = (next: "ssh" | "winrm") => {
    setConnectionType(next);
    if (!isEdit) {
      setPort(next === "winrm" ? "5985" : "22");
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    const trimmedHost = hostname.trim();
    const trimmedIp = ipAddress.trim();
    if (!trimmedHost || !trimmedIp) {
      setError("Hostname and IP address / FQDN are required.");
      return;
    }

    const parsedPort = port.trim() ? Number(port.trim()) : null;
    if (parsedPort !== null && (Number.isNaN(parsedPort) || parsedPort < 1 || parsedPort > 65535)) {
      setError("Port must be a number between 1 and 65535.");
      return;
    }

    const payload: HostPayload = {
      hostname: trimmedHost,
      ip_address: trimmedIp,
      connection_type: connectionType,
      ansible_port: parsedPort,
      ansible_user: ansibleUser.trim() || null,
      operating_system: operatingSystem || null,
      os_version: osVersion.trim() || null,
      group_id: groupId === "" ? null : Number(groupId),
      description: description.trim() || null,
    };

    setSaving(true);
    try {
      if (isEdit && host) {
        await updateHost(host.id, payload);
      } else {
        await createHost(payload);
      }
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save host");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
      <div className="w-full max-w-lg rounded-2xl border border-nx bg-nx-surface p-5 shadow-2xl">
        <div className="flex items-center justify-between pb-3 border-b border-nx">
          <h2 className="text-base font-semibold text-nx-text">
            {isEdit ? `Edit Host: ${host?.hostname}` : "Add Host"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-nx-muted hover:text-nx-text hover:bg-nx-subtle cursor-pointer"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3 text-xs">
          {error && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-rose-600 dark:text-rose-400">
              {error}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-nx-muted mb-1 font-medium">Hostname *</label>
              <input
                required
                value={hostname}
                onChange={(e) => setHostname(e.target.value)}
                placeholder="e.g. prod-web-01"
                className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text focus:outline-none focus:border-blue-500"
              />
            </div>
            <div>
              <label className="block text-nx-muted mb-1 font-medium">IP Address / FQDN *</label>
              <input
                required
                value={ipAddress}
                onChange={(e) => setIpAddress(e.target.value)}
                placeholder="e.g. 192.168.56.10"
                className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text font-mono focus:outline-none focus:border-blue-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-nx-muted mb-1 font-medium">Protocol</label>
              <select
                value={connectionType}
                onChange={(e) => handleConnChange(e.target.value as "ssh" | "winrm")}
                className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text focus:outline-none focus:border-blue-500"
              >
                <option value="ssh">SSH (Linux)</option>
                <option value="winrm">WinRM (Windows)</option>
              </select>
            </div>
            <div>
              <label className="block text-nx-muted mb-1 font-medium">Port</label>
              <input
                type="number"
                min={1}
                max={65535}
                value={port}
                onChange={(e) => setPort(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text font-mono focus:outline-none focus:border-blue-500"
              />
            </div>
            <div>
              <label className="block text-nx-muted mb-1 font-medium">Username</label>
              <input
                value={ansibleUser}
                onChange={(e) => setAnsibleUser(e.target.value)}
                placeholder={connectionType === "winrm" ? "Administrator" : "ubuntu"}
                className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text focus:outline-none focus:border-blue-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-nx-muted mb-1 font-medium">Operating System</label>
              <select
                value={operatingSystem}
                onChange={(e) => setOperatingSystem(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text focus:outline-none focus:border-blue-500"
              >
                {OS_OPTIONS.map((os) => (
                  <option key={os} value={os}>
                    {os}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-nx-muted mb-1 font-medium">OS Version</label>
              <input
                value={osVersion}
                onChange={(e) => setOsVersion(e.target.value)}
                placeholder="e.g. 24.04"
                className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text focus:outline-none focus:border-blue-500"
              />
            </div>
            <div>
              <label className="block text-nx-muted mb-1 font-medium">Group</label>
              <select
                value={groupId}
                onChange={(e) => setGroupId(e.target.value ? Number(e.target.value) : "")}
                className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text focus:outline-none focus:border-blue-500"
              >
                <option value="">Ungrouped</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block text-nx-muted mb-1 font-medium">Description</label>
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional notes or role"
              className="w-full px-3 py-2 rounded-lg bg-nx-subtle border border-nx text-nx-text focus:outline-none focus:border-blue-500"
            />
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-nx">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded-lg border border-nx text-nx-muted hover:text-nx-text cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-medium disabled:opacity-50 cursor-pointer"
            >
              {saving ? "Saving..." : isEdit ? "Save Changes" : "Add Host"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
