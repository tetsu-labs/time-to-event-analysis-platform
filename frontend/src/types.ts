export type Domain = "generic" | "hamster" | "saas" | "machine" | "server" | "clinical";

export type KmPoint = {
  time: number;
  survival: number;
  lower_95: number | null;
  upper_95: number | null;
};

export type RiskPoint = {
  time: number;
  at_risk: number;
  events_cumulative: number;
  censored_cumulative: number;
};

export type AnalysisResponse = {
  n: number;
  events: number;
  censored: number;
  km: Array<{
    group: string;
    n: number;
    events: number;
    median: number | null;
    timeline: KmPoint[];
    risk_table: RiskPoint[];
    censored_times: number[];
  }>;
  logrank_p: number | null;
  cox: Array<{
    variable: string;
    hazard_ratio: number;
    ci_lower_95: number;
    ci_upper_95: number;
    p_value: number;
  }>;
  ph_assumption: Array<{
    variable: string;
    p_value: number | null;
    passes_0_05: boolean | null;
    error?: string;
  }>;
  weibull_aft: Array<{
    variable: string;
    time_ratio: number | null;
    ci_lower_95: number | null;
    ci_upper_95: number | null;
    p_value: number | null;
    error?: string;
  }>;
  competing_risks: Array<{
    cause: number;
    timeline: Array<{
      time: number;
      cumulative_incidence: number;
    }>;
    error?: string;
  }>;
  recommendations: string[];
  metadata: Record<string, unknown>;
};
