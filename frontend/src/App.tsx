import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { AppLayout, type NavSection } from "./layouts/AppLayout";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ToastProvider } from "./components/glass";
import { usePathname } from "./public/usePublicRoute";
import { clearToken, fetchMe, getToken, logout, setUnauthorizedHandler } from "./services/api";
import type { User } from "./types";

// Lazy-load heavy modules and public marketing pages for fast initial load
const LoginPage = lazy(() => import("./pages/LoginPage").then((m) => ({ default: m.LoginPage })));
const DashboardPage = lazy(() => import("./dashboard/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const InventoryPage = lazy(() => import("./inventory/InventoryPage").then((m) => ({ default: m.InventoryPage })));
const PlaybooksPage = lazy(() => import("./playbooks/PlaybooksPage").then((m) => ({ default: m.PlaybooksPage })));
const PlaybookStudioPage = lazy(() => import("./playbooks/PlaybookStudioPage").then((m) => ({ default: m.PlaybookStudioPage })));
const RecommendationsPage = lazy(() => import("./playbooks/RecommendationsPage").then((m) => ({ default: m.RecommendationsPage })));
const SoftwarePage = lazy(() => import("./deployments/SoftwarePage").then((m) => ({ default: m.SoftwarePage })));
const ReportsPage = lazy(() => import("./reports/ReportsPage").then((m) => ({ default: m.ReportsPage })));
const JobsPage = lazy(() => import("./jobs/JobsPage").then((m) => ({ default: m.JobsPage })));
const UsersPage = lazy(() => import("./admin/UsersPage").then((m) => ({ default: m.UsersPage })));
const AuditPage = lazy(() => import("./admin/AuditPage").then((m) => ({ default: m.AuditPage })));
const SettingsPage = lazy(() => import("./settings/SettingsPage").then((m) => ({ default: m.SettingsPage })));
const MonitoringPage = lazy(() => import("./monitoring/MonitoringPage").then((m) => ({ default: m.MonitoringPage })));
const OnboardingPage = lazy(() => import("./onboarding/OnboardingPage").then((m) => ({ default: m.OnboardingPage })));
const AiAssistantPage = lazy(() => import("./ai/AiAssistantPage").then((m) => ({ default: m.AiAssistantPage })));
const AiCommandCenterPage = lazy(() => import("./ai/AiCommandCenterPage").then((m) => ({ default: m.AiCommandCenterPage })));
const AutonomousOpsPage = lazy(() => import("./autonomous/AutonomousOpsPage").then((m) => ({ default: m.AutonomousOpsPage })));
const RemoteAccessPage = lazy(() => import("./remote/RemoteAccessPage").then((m) => ({ default: m.RemoteAccessPage })));
const PublicLayout = lazy(() => import("./public/components/PublicLayout").then((m) => ({ default: m.PublicLayout })));
const HomePage = lazy(() => import("./public/pages/HomePage").then((m) => ({ default: m.HomePage })));
const FeaturesPage = lazy(() => import("./public/pages/FeaturesPage").then((m) => ({ default: m.FeaturesPage })));
const SolutionsPage = lazy(() => import("./public/pages/SolutionsPage").then((m) => ({ default: m.SolutionsPage })));
const ArchitecturePage = lazy(() => import("./public/pages/ArchitecturePage").then((m) => ({ default: m.ArchitecturePage })));
const DocumentationPage = lazy(() => import("./public/pages/DocumentationPage").then((m) => ({ default: m.DocumentationPage })));
const AboutPage = lazy(() => import("./public/pages/AboutPage").then((m) => ({ default: m.AboutPage })));

const VALID_SECTIONS = new Set<NavSection>([
  "dashboard",
  "inventory",
  "onboarding",
  "playbooks",
  "studio",
  "recommendations",
  "deployments",
  "jobs",
  "schedules",
  "remote",
  "terminal",
  "rdp",
  "monitoring",
  "reports",
  "users",
  "audit",
  "settings",
  "ai",
  "ai_center",
  "autonomous_ops",
]);

function sectionFromPathname(pathname: string): NavSection {
  if (!pathname.startsWith("/app/")) return "dashboard";
  const seg = pathname.slice(5).split("/")[0] as NavSection;
  return VALID_SECTIONS.has(seg) ? seg : "dashboard";
}

function RouteFallback() {
  return (
    <div className="min-h-[240px] flex items-center justify-center text-xs text-nx-muted">
      Loading view...
    </div>
  );
}

const PUBLIC_PATHS = new Set([
  "/",
  "/features",
  "/solutions",
  "/architecture",
  "/documentation",
  "/about",
]);

export function App() {
  const { pathname, navigate } = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [globalSearch, setGlobalSearch] = useState("");
  const [onboardingOs, setOnboardingOs] = useState<"windows" | "linux">("windows");
  const [aiInitialPrompt, setAiInitialPrompt] = useState("");

  const isAppRoute = pathname === "/app" || pathname.startsWith("/app/");
  const activeSection: NavSection = sectionFromPathname(pathname);

  const selectSection = useCallback(
    (section: NavSection) => {
      if (section !== "inventory") setGlobalSearch("");
      if (section !== "ai" && section !== "ai_center") setAiInitialPrompt("");
      const target = section === "dashboard" ? "/app" : `/app/${section}`;
      navigate(target);
    },
    [navigate]
  );

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
      navigate("/login", { replace: true });
    });
    return () => setUnauthorizedHandler(null);
  }, [navigate]);

  const loadUser = useCallback(async () => {
    const token = getToken();
    if (!token) {
      setUser(null);
      setCheckingAuth(false);
      return;
    }
    try {
      const me = await fetchMe();
      setUser(me);
    } catch {
      clearToken();
      setUser(null);
    } finally {
      setCheckingAuth(false);
    }
  }, []);

  useEffect(() => {
    loadUser();
  }, [loadUser]);

  // Keep /login and /app auth redirects deterministic once auth check finishes
  useEffect(() => {
    if (checkingAuth) return;
    if (isAppRoute && !user) {
      navigate("/login", { replace: true });
    } else if (pathname === "/login" && user) {
      navigate("/app", { replace: true });
    }
  }, [checkingAuth, isAppRoute, pathname, user, navigate]);

  const handleLogout = async () => {
    await logout();
    setUser(null);
    navigate("/");
  };

  const handleLoginSuccess = async () => {
    await loadUser();
    navigate("/app", { replace: true });
  };

  if (checkingAuth && (isAppRoute || pathname === "/login")) {
    return (
      <div className="nexus-app-canvas min-h-screen flex items-center justify-center text-nx-muted text-sm">
        Initializing NEXUSOPS...
      </div>
    );
  }

  // Public marketing/documentation pages
  if (PUBLIC_PATHS.has(pathname)) {
    return (
      <ErrorBoundary>
        <Suspense fallback={<RouteFallback />}>
          <PublicLayout
            currentPath={pathname}
            isAuthenticated={Boolean(user)}
            onNavigate={navigate}
          >
            {pathname === "/" && (
              <HomePage isAuthenticated={Boolean(user)} onNavigate={navigate} />
            )}
            {pathname === "/features" && <FeaturesPage onNavigate={navigate} />}
            {pathname === "/solutions" && <SolutionsPage onNavigate={navigate} />}
            {pathname === "/architecture" && <ArchitecturePage />}
            {pathname === "/documentation" && <DocumentationPage />}
            {pathname === "/about" && <AboutPage />}
          </PublicLayout>
        </Suspense>
      </ErrorBoundary>
    );
  }

  // Authentication route
  if (pathname === "/login") {
    return (
      <ErrorBoundary>
        <Suspense fallback={<RouteFallback />}>
          <LoginPage
            onLoginSuccess={handleLoginSuccess}
            onBackHome={() => navigate("/")}
          />
        </Suspense>
      </ErrorBoundary>
    );
  }

  // Fallback unknown public routes to the homepage
  if (!isAppRoute) {
    return (
      <ErrorBoundary>
        <Suspense fallback={<RouteFallback />}>
          <PublicLayout
            currentPath="/"
            isAuthenticated={Boolean(user)}
            onNavigate={navigate}
          >
            <HomePage isAuthenticated={Boolean(user)} onNavigate={navigate} />
          </PublicLayout>
        </Suspense>
      </ErrorBoundary>
    );
  }

  // Protected authenticated dashboard console (/app)
  if (!user) {
    return (
      <ErrorBoundary>
        <Suspense fallback={<RouteFallback />}>
          <LoginPage
            onLoginSuccess={handleLoginSuccess}
            onBackHome={() => navigate("/")}
          />
        </Suspense>
      </ErrorBoundary>
    );
  }

  return (
    <ToastProvider>
      <ErrorBoundary>
        <AppLayout
          user={user}
          activeSection={activeSection}
          onSelectSection={selectSection}
          onGlobalSearch={(q) => {
            setGlobalSearch(q);
            navigate("/app/inventory");
          }}
          onLogout={handleLogout}
        >
          <Suspense fallback={<RouteFallback />}>
            {activeSection === "dashboard" && (
              <DashboardPage
                username={user.username}
                userRole={user.role}
                onNavigate={selectSection}
                onQuickOnboard={(os) => {
                  setOnboardingOs(os);
                  selectSection("onboarding");
                }}
                onAskAi={(prompt) => {
                  setAiInitialPrompt(prompt);
                  selectSection("ai_center");
                }}
              />
            )}
            {activeSection === "inventory" && <InventoryPage initialSearch={globalSearch} />}
            {activeSection === "playbooks" && <PlaybooksPage user={user} />}
            {activeSection === "studio" && <PlaybookStudioPage user={user} />}
            {activeSection === "recommendations" && <RecommendationsPage />}
            {activeSection === "deployments" && <SoftwarePage user={user} />}
            {activeSection === "reports" && <ReportsPage />}
            {activeSection === "jobs" && <JobsPage user={user} initialTab="jobs" />}
            {activeSection === "schedules" && <JobsPage user={user} initialTab="schedules" />}
            {activeSection === "users" && <UsersPage />}
            {activeSection === "audit" && <AuditPage />}
            {activeSection === "settings" && <SettingsPage />}
            {activeSection === "monitoring" && <MonitoringPage user={user} />}
            {activeSection === "onboarding" && <OnboardingPage initialOs={onboardingOs} />}
            {activeSection === "ai" && <AiAssistantPage initialPrompt={aiInitialPrompt} user={user} />}
            {activeSection === "ai_center" && (
              <AiCommandCenterPage user={user} initialPrompt={aiInitialPrompt} />
            )}
            {activeSection === "autonomous_ops" && <AutonomousOpsPage user={user} />}
            {(activeSection === "remote" || activeSection === "terminal") && (
              <RemoteAccessPage initialSection="ssh" />
            )}
            {activeSection === "rdp" && <RemoteAccessPage initialSection="rdp" />}
          </Suspense>
        </AppLayout>
      </ErrorBoundary>
    </ToastProvider>
  );
}

export default App;
