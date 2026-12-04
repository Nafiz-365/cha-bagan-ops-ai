"use client";

import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import Link from "next/link";
import { Activity, House, OctagonX, Play, Power, RefreshCw, Search } from "lucide-react";

import AgentHistoryTab from "@/components/AgentHistoryTab";
import AttributeTab from "@/components/AttributeTab";
import ObserveTab from "@/components/ObserveTab";
import RemediateTab from "@/components/RemediateTab";
import ServicesSheet from "@/components/ServicesSheet";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupAction,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarTrigger,
  useSidebar,
} from "@/components/ui/sidebar";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { TooltipProvider } from "@/components/ui/tooltip";
import { API_BASE, api, describeError } from "@/lib/api";
import { SEVERITY_CLASS, STATUS_CLASS, burn } from "@/lib/format";
import { cn } from "@/lib/utils";
import type {
  AutonomyLevel,
  AutonomyStatus,
  IncidentDetail,
  IncidentFilters,
  IncidentSummary,
  Ready,
  Role,
  ScenarioId,
  Severity,
  Status,
} from "@/types/ops";

const ROLES: Role[] = ["sre-oncall", "platform-engineer", "service-owner", "engineering-manager"];
const ROLE_LABEL: Record<Role, string> = {
  "sre-oncall": "SRE on-call",
  "platform-engineer": "Platform engineer",
  "service-owner": "Service owner",
  "engineering-manager": "Engineering manager",
};
const SCENARIOS: ScenarioId[] = ["A", "B", "C", "D", "E", "F", "G", "H"];
const LEVELS: AutonomyLevel[] = ["L0", "L1", "L2", "L3"];
const POLL_MS = 10_000;

const SEVERITIES: Severity[] = ["SEV-1", "SEV-2", "SEV-3", "UNATTRIBUTED"];
const STATUSES: Status[] = [
  "DETECTED",
  "ATTRIBUTING",
  "ATTRIBUTED",
  "NEEDS_REVIEW",
  "PLANNING",
  "AWAITING_APPROVAL",
  "EXECUTING",
  "VERIFYING",
  "RESOLVED",
  "ESCALATED",
];
const ALL = "all";

type HealthState = { state: "unknown" | "ok" | "down"; instance?: string };
type ReadyState = { state: "unknown" | "ready" | "not-ready"; checks: Record<string, boolean>; reasoning?: string };

function IncidentMenuItem({
  incident,
  active,
  onSelect,
}: {
  incident: IncidentSummary;
  active: boolean;
  onSelect: (id: string) => void;
}) {
  const { isMobile, setOpenMobile } = useSidebar();
  return (
    <SidebarMenuItem>
      <SidebarMenuButton
        isActive={active}
        onClick={() => {
          onSelect(incident.id);
          if (isMobile) setOpenMobile(false);
        }}
        className="h-auto flex-col items-stretch gap-2 rounded-lg border border-transparent px-3 py-2.5 hover:border-sidebar-border hover:bg-sidebar-accent data-active:border-leaf/40 data-active:bg-sidebar-accent"
      >
        <div className="flex items-center justify-between gap-2">
          <span className="flex min-w-0 items-center gap-1.5 font-mono text-xs">
            <span className="truncate font-medium">{incident.id}</span>
            <span className="shrink-0 text-faint">· {incident.scenario}</span>
          </span>
          {incident.burn_rate !== null && (
            <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
              {burn(incident.burn_rate)}
            </span>
          )}
        </div>
        <span className="line-clamp-2 text-left text-xs leading-relaxed font-normal text-muted-foreground">
          {incident.summary}
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="outline" className={cn("h-5 px-1.5 text-[10px]", SEVERITY_CLASS[incident.severity])}>
            {incident.severity}
          </Badge>
          <Badge variant="outline" className={cn("h-5 px-1.5 text-[10px]", STATUS_CLASS[incident.status])}>
            {incident.status}
          </Badge>
        </div>
      </SidebarMenuButton>
    </SidebarMenuItem>
  );
}

/** /ready answers 503 with the same body when a check fails, so read it from the error's extra fields too. */
function readyFrom(res: Awaited<ReturnType<typeof api.ready>>): ReadyState {
  const body: Partial<Ready> = res.ok ? res.data : (res.error.extra as Partial<Ready>);
  if (!body || typeof body.ready !== "boolean") return { state: "not-ready", checks: {} };
  return { state: body.ready ? "ready" : "not-ready", checks: body.checks ?? {}, reasoning: body.reasoning };
}
type Notice = { kind: "error" | "info"; title: string; text: string } | null;
type LevelScope = "incident" | "global";

export default function ConsolePage() {
  const [role, setRole] = useState<Role>("sre-oncall");
  const [health, setHealth] = useState<HealthState>({ state: "unknown" });
  const [readiness, setReadiness] = useState<ReadyState>({ state: "unknown", checks: {} });
  const [filters, setFilters] = useState<IncidentFilters>({});
  const [incidentSearch, setIncidentSearch] = useState("");
  const [autonomy, setAutonomy] = useState<AutonomyStatus | null>(null);
  const [incidents, setIncidents] = useState<IncidentSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [active, setActive] = useState<IncidentDetail | null>(null);
  const [running, setRunning] = useState<ScenarioId | null>(null);
  const [pick, setPick] = useState<ScenarioId>("A");
  const [killBusy, setKillBusy] = useState(false);
  const [levelBusy, setLevelBusy] = useState(false);
  const [levelScope, setLevelScope] = useState<LevelScope>("incident");
  const [notice, setNotice] = useState<Notice>(null);
  const activeIdRef = useRef<string | null>(null);

  const showError = useCallback((title: string, text: string) => setNotice({ kind: "error", title, text }), []);

  const loadHealth = useCallback(async () => {
    const res = await api.health();
    setHealth(res.ok ? { state: res.data.status === "ok" ? "ok" : "down", instance: res.data.instance } : { state: "down" });
  }, []);

  const loadReady = useCallback(async () => {
    setReadiness(readyFrom(await api.ready()));
  }, []);

  const loadAutonomy = useCallback(async (incidentId?: string | null) => {
    const res = await api.autonomy(incidentId ?? undefined);
    if (res.ok) setAutonomy(res.data);
  }, []);

  const loadIncidents = useCallback(async () => {
    const res = await api.incidents(filters);
    if (res.ok) setIncidents(res.data);
  }, [filters]);

  const loadIncident = useCallback(
    async (id: string) => {
      const res = await api.incident(id);
      if (!res.ok) {
        showError(`Could not load ${id}`, describeError(res.error));
        return;
      }
      if (activeIdRef.current === id) setActive(res.data);
    },
    [showError],
  );

  const selectIncident = useCallback(
    (id: string) => {
      activeIdRef.current = id;
      setActiveId(id);
      void loadIncident(id);
      void loadAutonomy(id);
    },
    [loadIncident, loadAutonomy],
  );

  // Initial load + polling (health, incident list, autonomy).
  useEffect(() => {
    const tick = () => {
      void loadHealth();
      void loadReady();
      void loadIncidents();
      void loadAutonomy(activeIdRef.current);
    };
    tick();
    const timer = setInterval(tick, POLL_MS);
    return () => clearInterval(timer);
  }, [loadHealth, loadReady, loadIncidents, loadAutonomy]);

  async function runScenario(id: ScenarioId) {
    setRunning(id);
    setNotice(null);
    const res = await api.runScenario(id, role);
    setRunning(null);
    if (!res.ok) {
      showError(`Scenario ${id} failed`, describeError(res.error));
      return;
    }
    await loadIncidents();
    if (res.data.incident) {
      activeIdRef.current = res.data.incident.id;
      setActiveId(res.data.incident.id);
      setActive(res.data.incident);
      void loadAutonomy(res.data.incident.id);
      if (res.data.replayed) {
        setNotice({ kind: "info", title: `Scenario ${id} replayed`, text: `Existing incident ${res.data.incident.id} reused (idempotent replay).` });
      }
    } else {
      setNotice({ kind: "info", title: `Scenario ${id}: ${res.data.scenario}`, text: res.data.message ?? "no anomaly detected" });
    }
  }

  async function toggleKillSwitch(engaged: boolean) {
    if (engaged && !window.confirm("Engage the kill switch? Every incident drops to L0 (observe only) from the next agent step.")) {
      return;
    }
    setKillBusy(true);
    const res = await api.setKillSwitch({ operator: role, engaged, reason: `console ${engaged ? "engage" : "release"} by ${role}` });
    setKillBusy(false);
    if (!res.ok) showError("Kill switch refused", describeError(res.error));
    else setNotice({ kind: "info", title: engaged ? "Kill switch engaged" : "Kill switch released", text: res.data.effect });
    await loadAutonomy(activeIdRef.current);
    if (activeIdRef.current) void loadIncident(activeIdRef.current);
  }

  async function setLevel(level: AutonomyLevel) {
    // "This incident" falls back to the global cap when no incident is selected.
    const incidentId = levelScope === "incident" ? activeIdRef.current : null;
    setLevelBusy(true);
    const res = await api.setAutonomyLevel({
      operator: role,
      level,
      ...(incidentId ? { incident_id: incidentId } : {}),
      reason: `console change by ${role}`,
    });
    setLevelBusy(false);
    if (!res.ok) {
      showError("Autonomy change refused", describeError(res.error));
    } else {
      const note = typeof res.data.note === "string" ? ` (${res.data.note})` : "";
      setNotice({
        kind: "info",
        title: incidentId ? `Autonomy cap for ${incidentId} set to ${level}` : `Global autonomy cap set to ${level}`,
        text: `Effective default now ${String(res.data.effective_default ?? "—")}${note}`,
      });
    }
    await loadAutonomy(activeIdRef.current);
    if (activeIdRef.current) void loadIncident(activeIdRef.current);
  }

  const handleRecomputed = useCallback(
    (summaries: IncidentSummary[]) => {
      if (summaries.length) {
        setIncidents((prev) => {
          const byId = new Map(summaries.map((s) => [s.id, s]));
          return prev.map((p) => byId.get(p.id) ?? p);
        });
      }
      void loadIncidents();
      if (activeIdRef.current) void loadIncident(activeIdRef.current);
    },
    [loadIncidents, loadIncident],
  );

  // After an operator action (attribution, plan, approval, action, verification, closure): reload everything
  // that action can change, from the API (status, history, plans, autonomy).
  const refreshActive = useCallback(() => {
    void loadIncidents();
    if (activeIdRef.current) void loadIncident(activeIdRef.current);
    void loadAutonomy(activeIdRef.current);
  }, [loadIncidents, loadIncident, loadAutonomy]);

  // API status goes to the browser console, once per change (not on every poll).
  const lastStatusLog = useRef("");
  useEffect(() => {
    if (health.state === "unknown" || (health.state === "ok" && readiness.state === "unknown")) return;
    const detail = {
      api: API_BASE,
      instance: health.instance,
      ready: readiness.state === "ready",
      checks: readiness.checks,
      reasoning: readiness.reasoning,
    };
    const signature = JSON.stringify([health.state, detail]);
    if (signature === lastStatusLog.current) return;
    lastStatusLog.current = signature;
    if (health.state === "ok" && readiness.state === "ready") console.info("[ops] API ok", detail);
    else console.warn(health.state === "down" ? "[ops] API down" : "[ops] API not ready", detail);
  }, [health, readiness]);

  const filtered = Boolean(filters.severity || filters.status || incidentSearch.trim());
  const searchTerm = incidentSearch.trim().toLocaleLowerCase();
  const visibleIncidents = searchTerm
    ? incidents.filter((incident) =>
        [incident.id, incident.scenario, incident.service, incident.summary]
          .join(" ")
          .toLocaleLowerCase()
          .includes(searchTerm),
      )
    : incidents;
  const apiDown = health.state === "down";
  const apiNotReady = !apiDown && health.state === "ok" && readiness.state === "not-ready";
  const apiStatus =
    health.state === "unknown"
      ? "Connecting"
      : apiDown
        ? "API offline"
        : readiness.state === "ready"
          ? "API ready"
          : readiness.state === "unknown"
            ? "Checking readiness"
            : "API not ready";
  const apiStatusClass =
    apiDown ? "state state-bad" : health.state === "ok" && readiness.state === "ready" ? "state state-leaf" : "state state-warn";
  const failingChecks = Object.entries(readiness.checks)
    .filter(([, ok]) => !ok)
    .map(([k]) => k);
  const killOn = Boolean(autonomy?.kill_switch);
  const effectiveLevel: string = killOn
    ? "L0"
    : active?.autonomy ?? autonomy?.global_cap ?? autonomy?.config_default ?? "—";
  const scopeIsIncident = levelScope === "incident" && activeId !== null;
  const currentCap = scopeIsIncident ? autonomy?.incident_cap ?? null : autonomy?.global_cap ?? null;

  return (
    <TooltipProvider>
      <SidebarProvider style={{ "--sidebar-width": "18rem" } as CSSProperties}>
        <Sidebar>
          <SidebarHeader className="border-b border-sidebar-border px-4 py-4">
            <Link
              href="/"
              className="flex min-w-0 items-center gap-3 rounded-md focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
              title="Home"
            >
              <span className="flex size-9 shrink-0 items-center justify-center rounded-lg border border-leaf/20 bg-leaf/10">
                <Activity className="size-4 text-leaf" aria-hidden />
              </span>
              <span className="min-w-0">
                <span className="block truncate font-display text-base leading-none font-medium">CHA-BAGAN OPS AI</span>
                <span className="mt-1 block text-[11px] text-muted-foreground">Incident operations</span>
              </span>
            </Link>
          </SidebarHeader>

          <SidebarContent className="min-h-0 overflow-y-auto">
            <SidebarGroup className="min-h-0 flex-1 p-3">
              <SidebarGroupLabel className="h-9 pr-8 text-[11px] font-semibold tracking-[0.12em] uppercase">
                <span>Incidents</span>
                <Badge variant="secondary" className="ml-auto h-5 min-w-5 justify-center px-1.5 font-mono text-[10px]">
                  {visibleIncidents.length}
                </Badge>
              </SidebarGroupLabel>
              <SidebarGroupAction title="Refresh incidents" onClick={() => void loadIncidents()}>
                <RefreshCw />
                <span className="sr-only">Refresh incidents</span>
              </SidebarGroupAction>
              <SidebarGroupContent className="flex min-h-0 flex-1 flex-col gap-3">
                <div className="relative">
                  <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
                  <Input
                    value={incidentSearch}
                    onChange={(event) => setIncidentSearch(event.target.value)}
                    placeholder="Search incidents"
                    aria-label="Search incidents"
                    className="h-9 pl-8 text-xs"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <Select
                    value={filters.severity ?? ALL}
                    onValueChange={(v) =>
                      setFilters((f) => ({ ...f, severity: v && v !== ALL ? (v as Severity) : undefined }))
                    }
                  >
                    <SelectTrigger size="sm" className="w-full" aria-label="Filter by severity">
                      <SelectValue>{(v: string) => (v === ALL ? "Any severity" : v)}</SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={ALL}>Any severity</SelectItem>
                      {SEVERITIES.map((s) => (
                        <SelectItem key={s} value={s}>
                          {s}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Select
                    value={filters.status ?? ALL}
                    onValueChange={(v) =>
                      setFilters((f) => ({ ...f, status: v && v !== ALL ? (v as Status) : undefined }))
                    }
                  >
                    <SelectTrigger size="sm" className="w-full" aria-label="Filter by status">
                      <SelectValue>{(v: string) => (v === ALL ? "Any status" : v)}</SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={ALL}>Any status</SelectItem>
                      {STATUSES.map((s) => (
                        <SelectItem key={s} value={s}>
                          {s}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                {visibleIncidents.length === 0 ? (
                  <Empty className="min-h-28 flex-none border border-dashed border-sidebar-border p-4 md:p-4">
                    <EmptyHeader>
                      <EmptyTitle className="text-sm">
                        {incidents.length === 0 ? "No incidents yet" : "No matching incidents"}
                      </EmptyTitle>
                      <EmptyDescription className="text-xs">
                        {incidents.length === 0 ? "Replay a scenario below to get started" : "Try another search or clear filters"}
                      </EmptyDescription>
                    </EmptyHeader>
                    {incidents.length > 0 && filtered && (
                      <Button
                        variant="ghost"
                        size="xs"
                        onClick={() => {
                          setIncidentSearch("");
                          setFilters({});
                        }}
                      >
                        Clear search and filters
                      </Button>
                    )}
                  </Empty>
                ) : (
                  <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pr-1">
                    <SidebarMenu className="gap-1.5">
                      {visibleIncidents.map((i) => (
                        <IncidentMenuItem
                          key={i.id}
                          incident={i}
                          active={i.id === activeId}
                          onSelect={selectIncident}
                        />
                      ))}
                    </SidebarMenu>
                  </div>
                )}
              </SidebarGroupContent>
            </SidebarGroup>

            <SidebarGroup className="shrink-0 border-t border-sidebar-border px-3 pt-3 pb-4">
              <SidebarGroupLabel className="h-8 px-1 text-[11px] font-semibold tracking-[0.12em] uppercase">
                Run a fixture scenario
              </SidebarGroupLabel>
              <SidebarGroupContent className="flex items-center gap-2">
                <Select value={pick} onValueChange={(v) => v && setPick(v as ScenarioId)}>
                  <SelectTrigger size="sm" className="h-9 flex-1" aria-label="Scenario">
                    <SelectValue>{(v: ScenarioId) => `Scenario ${v}`}</SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {SCENARIOS.map((s) => (
                      <SelectItem key={s} value={s}>
                        Scenario {s}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button size="sm" className="h-9 px-3" disabled={running !== null} onClick={() => void runScenario(pick)}>
                  {running ? <RefreshCw className="size-4 animate-spin" aria-hidden /> : <Play className="size-4" aria-hidden />}
                  {running ? "Running" : "Run"}
                </Button>
              </SidebarGroupContent>
            </SidebarGroup>
          </SidebarContent>

          <SidebarFooter className="shrink-0 gap-4 border-t border-sidebar-border bg-sidebar px-4 py-4">
            <div className="flex flex-col gap-2">
              <span className="text-[11px] font-semibold tracking-[0.12em] text-muted-foreground uppercase">Operator role</span>
              <Select value={role} onValueChange={(v) => v && setRole(v as Role)}>
                <SelectTrigger size="sm" className="h-9 w-full" aria-label="Role">
                  <SelectValue>{(v: Role) => ROLE_LABEL[v]}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {ROLES.map((r) => (
                    <SelectItem key={r} value={r}>
                      {ROLE_LABEL[r]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold tracking-[0.12em] text-muted-foreground uppercase">Autonomy cap</span>
                <span className="font-mono text-[11px] text-faint" title="Effective default level">
                  effective {effectiveLevel}
                </span>
              </div>
              <Select value={levelScope} onValueChange={(v) => v && setLevelScope(v as LevelScope)}>
                <SelectTrigger size="sm" className="h-9 w-full" aria-label="Autonomy scope">
                  <SelectValue>{(v: LevelScope) => (v === "incident" ? "This incident" : "Global")}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="incident" disabled={activeId === null}>
                    This incident
                  </SelectItem>
                  <SelectItem value="global">Global</SelectItem>
                </SelectContent>
              </Select>
              <ToggleGroup
                variant="outline"
                size="sm"
                className="w-full"
                value={currentCap ? [currentCap] : []}
                onValueChange={(v: unknown[]) => {
                  const lv = v[0] as AutonomyLevel | undefined;
                  if (lv) void setLevel(lv);
                }}
                disabled={levelBusy || killOn || autonomy === null}
                aria-label="Set autonomy level"
                title={
                  scopeIsIncident
                    ? `Cap for ${activeId}: only lowers config levels, never raises them`
                    : "Global cap: lowers every level platform-wide"
                }
              >
                {LEVELS.map((lv) => (
                  <ToggleGroupItem key={lv} value={lv} className="flex-1 font-mono">
                    {lv}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
              <span className="font-mono text-[11px] text-faint">cap {currentCap ?? "none"}</span>
            </div>
          </SidebarFooter>
        </Sidebar>

        <SidebarInset className="min-w-0">
          {killOn && (
            <div role="alert" className="bg-bad-fill px-6 py-2 text-center text-xs font-medium text-white">
              Kill switch engaged: every incident is at L0 (observe only) and agent actions are refused
            </div>
          )}
          <header
            className={cn(
              "sticky top-0 z-20 flex min-h-12 flex-wrap items-center gap-2 border-b bg-background px-3 py-2 sm:h-12 sm:flex-nowrap sm:gap-3 sm:px-4 sm:py-0",
              killOn ? "border-bad/60" : "border-border",
            )}
          >
            <SidebarTrigger />
            <Link
              href="/"
              className="inline-flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
              aria-label="Home"
              title="Home"
            >
              <House className="size-4" aria-hidden />
            </Link>
            <Separator orientation="vertical" className="h-4" />
            <span className="min-w-0 truncate text-sm text-muted-foreground">Kolapata Pay · payments</span>
            <Badge variant="outline" className={cn("ml-auto hidden shrink-0 text-[10px] sm:inline-flex", apiStatusClass)} aria-live="polite">
              {apiStatus}
            </Badge>
            <div className="ml-auto flex shrink-0 items-center gap-1.5 sm:ml-0 sm:gap-2">
              <ServicesSheet />
              <ThemeToggle />
              {killOn ? (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={killBusy || autonomy === null}
                  onClick={() => void toggleKillSwitch(false)}
                  className="border-bad/60 text-bad"
                >
                  <Power className="size-4" aria-hidden />
                  Release kill switch
                </Button>
              ) : (
                <Button
                  size="sm"
                  disabled={killBusy || autonomy === null}
                  onClick={() => void toggleKillSwitch(true)}
                  className="bg-bad-fill text-white hover:bg-bad-fill/90"
                  aria-label="Engage kill switch"
                >
                  <OctagonX className="size-4" aria-hidden />
                  Kill switch
                </Button>
              )}
            </div>
          </header>

          <div className="mx-auto flex w-full min-w-0 max-w-[1600px] flex-1 flex-col gap-4 p-4 sm:gap-6 sm:p-6">
            {(apiDown || apiNotReady) && (
              <Alert variant="destructive">
                <AlertTitle>{apiDown ? "API down" : "API not ready"}</AlertTitle>
                <AlertDescription>
                  {apiDown ? (
                    <>
                      Cannot reach <span className="font-mono">{API_BASE}</span>. Retrying every {POLL_MS / 1000} s.
                    </>
                  ) : (
                    <>
                      GET /ready failed
                      {failingChecks.length > 0 && (
                        <>
                          : <span className="font-mono">{failingChecks.map((k) => `${k}: FAIL`).join(", ")}</span>
                        </>
                      )}
                      .
                    </>
                  )}
                </AlertDescription>
              </Alert>
            )}

            {notice && (
              <Alert variant={notice.kind === "error" ? "destructive" : "default"}>
                <AlertTitle>{notice.title}</AlertTitle>
                <AlertDescription className="flex items-start justify-between gap-4">
                  <span className="break-all">{notice.text}</span>
                  <Button variant="ghost" size="sm" onClick={() => setNotice(null)}>
                    Dismiss
                  </Button>
                </AlertDescription>
              </Alert>
            )}

            {!active ? (
              <Empty className="min-h-[320px] flex-1 border border-dashed bg-card/60 px-4 sm:px-6">
                <EmptyHeader>
                  <EmptyTitle>No incident open</EmptyTitle>
                  <EmptyDescription>Replay a scenario or pick an incident from the sidebar</EmptyDescription>
                </EmptyHeader>
                <Button disabled={running !== null} onClick={() => void runScenario(pick)}>
                  {running ? <RefreshCw className="size-4 animate-spin" aria-hidden /> : <Play className="size-4" aria-hidden />}
                  {running ? `Running scenario ${running}` : `Run scenario ${pick}`}
                </Button>
              </Empty>
            ) : (
              <>
                <section className="flex min-w-0 flex-col gap-3 rounded-xl border bg-card p-4 shadow-sm sm:p-5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm text-muted-foreground">{active.id}</span>
                    <span className="text-faint" aria-hidden>·</span>
                    <span className="font-mono text-xs text-faint">{active.scenario_ref}</span>
                    <Badge variant="outline" className={SEVERITY_CLASS[active.severity]}>
                      {active.severity}
                    </Badge>
                    <Badge variant="outline" className={STATUS_CLASS[active.status]}>
                      {active.status}
                    </Badge>
                  </div>
                  <h1 className="font-heading text-xl leading-7 font-medium text-balance sm:text-2xl">{active.summary}</h1>
                  <p className="font-mono text-xs text-faint">
                    {active.service} · {active.created_at_display}
                  </p>
                  {active.severity_reason && <p className="text-sm text-muted-foreground">{active.severity_reason}</p>}
                </section>

                <Tabs defaultValue="observe" className="min-w-0 flex-1 gap-4 sm:gap-6">
                  <TabsList variant="line" className="no-scrollbar w-full justify-start overflow-x-auto border-b border-border">
                    <TabsTrigger value="observe" className="flex-none whitespace-nowrap px-3">Observe</TabsTrigger>
                    <TabsTrigger value="attribute" className="flex-none whitespace-nowrap px-3">Attribute</TabsTrigger>
                    <TabsTrigger value="remediate" className="flex-none whitespace-nowrap px-3">Remediate</TabsTrigger>
                    <TabsTrigger value="agent" className="flex-none whitespace-nowrap px-3">Agent &amp; history</TabsTrigger>
                  </TabsList>
                  <TabsContent value="observe">
                    <ObserveTab incident={active} role={role} onRecomputed={handleRecomputed} onError={showError} />
                  </TabsContent>
                  <TabsContent value="attribute">
                    <AttributeTab key={active.id} incident={active} role={role} onChanged={refreshActive} onError={showError} />
                  </TabsContent>
                  <TabsContent value="remediate">
                    <RemediateTab key={active.id} incident={active} role={role} onChanged={refreshActive} onError={showError} />
                  </TabsContent>
                  <TabsContent value="agent">
                    <AgentHistoryTab
                      key={active.id}
                      incident={active}
                      role={role}
                      killSwitch={killOn}
                      onChanged={refreshActive}
                      onError={showError}
                    />
                  </TabsContent>
                </Tabs>
              </>
            )}
          </div>
        </SidebarInset>
      </SidebarProvider>
    </TooltipProvider>
  );
}
