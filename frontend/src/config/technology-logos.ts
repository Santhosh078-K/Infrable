export type TechnologyId =
  | "ubuntu"
  | "debian"
  | "kali"
  | "rocky"
  | "almalinux"
  | "rhel"
  | "centos"
  | "windows"
  | "linux"
  | "server"
  | "ansible"
  | "python"
  | "docker"
  | "git"
  | "github"
  | "zabbix"
  | "ssh"
  | "vnc"
  | "rdp"
  | "guacamole"
  | "ollama"
  | "gemini"
  | "openai"
  | "sqlite"
  | "postgresql"
  | "react"
  | "typescript"
  | "vite"
  | "tailwind"
  | "fastapi"
  | "sqlalchemy";

export interface TechnologyMeta {
  id: TechnologyId;
  name: string;
  category:
    | "os"
    | "automation"
    | "monitoring"
    | "remote"
    | "ai"
    | "database"
    | "stack";
  color: string;
  badgeText: string;
}

export const TECHNOLOGY_REGISTRY: Record<TechnologyId, TechnologyMeta> = {
  ubuntu: { id: "ubuntu", name: "Ubuntu", category: "os", color: "#E95420", badgeText: "UB" },
  debian: { id: "debian", name: "Debian", category: "os", color: "#A80030", badgeText: "DB" },
  kali: { id: "kali", name: "Kali Linux", category: "os", color: "#268BEE", badgeText: "KL" },
  rocky: { id: "rocky", name: "Rocky Linux", category: "os", color: "#10B981", badgeText: "RL" },
  almalinux: { id: "almalinux", name: "AlmaLinux", category: "os", color: "#0069DA", badgeText: "AL" },
  rhel: { id: "rhel", name: "Red Hat Enterprise Linux", category: "os", color: "#EE0000", badgeText: "RH" },
  centos: { id: "centos", name: "CentOS", category: "os", color: "#932279", badgeText: "CO" },
  windows: { id: "windows", name: "Windows", category: "os", color: "#0078D4", badgeText: "WIN" },
  linux: { id: "linux", name: "Linux", category: "os", color: "#F59E0B", badgeText: "LNX" },
  server: { id: "server", name: "Server", category: "os", color: "#64748B", badgeText: "SRV" },
  ansible: { id: "ansible", name: "Ansible", category: "automation", color: "#EE0000", badgeText: "ANS" },
  python: { id: "python", name: "Python", category: "automation", color: "#3776AB", badgeText: "PY" },
  docker: { id: "docker", name: "Docker", category: "automation", color: "#2496ED", badgeText: "DCK" },
  git: { id: "git", name: "Git", category: "automation", color: "#F05032", badgeText: "GIT" },
  github: { id: "github", name: "GitHub", category: "automation", color: "#6E5494", badgeText: "GH" },
  zabbix: { id: "zabbix", name: "Zabbix", category: "monitoring", color: "#D40000", badgeText: "ZBX" },
  ssh: { id: "ssh", name: "SSH", category: "remote", color: "#10B981", badgeText: "SSH" },
  vnc: { id: "vnc", name: "VNC", category: "remote", color: "#8B5CF6", badgeText: "VNC" },
  rdp: { id: "rdp", name: "RDP", category: "remote", color: "#0078D4", badgeText: "RDP" },
  guacamole: { id: "guacamole", name: "Apache Guacamole", category: "remote", color: "#306998", badgeText: "GUA" },
  ollama: { id: "ollama", name: "Ollama", category: "ai", color: "#0EA5E9", badgeText: "OLM" },
  gemini: { id: "gemini", name: "Google Gemini", category: "ai", color: "#4285F4", badgeText: "GEM" },
  openai: { id: "openai", name: "OpenAI", category: "ai", color: "#10A37F", badgeText: "OAI" },
  sqlite: { id: "sqlite", name: "SQLite", category: "database", color: "#003B57", badgeText: "SQL" },
  postgresql: { id: "postgresql", name: "PostgreSQL", category: "database", color: "#336791", badgeText: "PG" },
  react: { id: "react", name: "React", category: "stack", color: "#61DAFB", badgeText: "RCT" },
  typescript: { id: "typescript", name: "TypeScript", category: "stack", color: "#3178C6", badgeText: "TS" },
  vite: { id: "vite", name: "Vite", category: "stack", color: "#646CFF", badgeText: "VT" },
  tailwind: { id: "tailwind", name: "Tailwind CSS", category: "stack", color: "#06B6D4", badgeText: "TW" },
  fastapi: { id: "fastapi", name: "FastAPI", category: "stack", color: "#009688", badgeText: "API" },
  sqlalchemy: { id: "sqlalchemy", name: "SQLAlchemy", category: "stack", color: "#D71F00", badgeText: "ORM" },
};

/**
 * Resolve an OS name/type string from host facts or inventory into a TechnologyId.
 */
export function resolveOsTechnology(
  osName?: string | null,
  osType?: string | null,
  connectionType?: string | null
): TechnologyId {
  const raw = `${osName || ""} ${osType || ""}`.toLowerCase();
  if (raw.includes("ubuntu")) return "ubuntu";
  if (raw.includes("debian")) return "debian";
  if (raw.includes("kali")) return "kali";
  if (raw.includes("rocky")) return "rocky";
  if (raw.includes("alma")) return "almalinux";
  if (raw.includes("red hat") || raw.includes("rhel")) return "rhel";
  if (raw.includes("centos")) return "centos";
  if (raw.includes("win") || connectionType === "winrm") return "windows";
  if (raw.includes("linux") || connectionType === "ssh") return "linux";
  return "server";
}
