import { useEffect, useMemo, useState } from "react";
import Papa from "papaparse";
import type { AnalysisResponse, Domain, KmPoint } from "./types";

const presets: Record<Domain,{label:string;hint:string}> = {
  generic:{label:"汎用",hint:"任意の time/event/group/covariate を解析"},
  hamster:{label:"ハムスター寿命",hint:"死亡までの日数・餌・体重・近交係数"},
  saas:{label:"SaaS解約",hint:"契約継続日数・解約・料金プラン・利用量"},
  machine:{label:"機械故障",hint:"稼働時間・故障・機種・負荷"},
  server:{label:"サーバー障害",hint:"稼働時間・障害・構成・CPU/メモリ"},
  clinical:{label:"臨床生存",hint:"追跡期間・死亡/再発・治療群・共変量"}
};

const apiBase = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

function survivalAt(points: KmPoint[], t:number){
  let y=1;
  for(const p of points){
    if(p.time>t) break;
    y=p.survival;
  }
  return y;
}

function KMChart({result}:{result:AnalysisResponse}){
  const width=820, height=360, left=58, right=20, top=24, bottom=52;
  const groups=result.km;
  const maxTime=Math.max(1,...groups.flatMap(g=>g.timeline.map(p=>p.time)));
  const x=(t:number)=>left+(t/maxTime)*(width-left-right);
  const y=(s:number)=>top+(1-s)*(height-top-bottom);
  const palette=["#58a6ff","#f78166","#3fb950","#d2a8ff","#e3b341","#79c0ff"];

  const stepPath=(pts:KmPoint[])=>{
    if(!pts.length) return "";
    let d=`M ${x(0)} ${y(1)}`;
    let prev=1;
    for(const p of pts){
      d+=` L ${x(p.time)} ${y(prev)} L ${x(p.time)} ${y(p.survival)}`;
      prev=p.survival;
    }
    return d;
  };

  const ciPath=(pts:KmPoint[])=>{
    const valid=pts.filter(p=>p.lower_95!=null&&p.upper_95!=null);
    if(valid.length<2) return "";
    const upper=valid.map(p=>`${x(p.time)},${y(p.upper_95!)}`).join(" ");
    const lower=[...valid].reverse().map(p=>`${x(p.time)},${y(p.lower_95!)}`).join(" ");
    return `M ${upper.replaceAll(" "," L ")} L ${lower.replaceAll(" "," L ")} Z`;
  };

  return <div className="km-wrap">
    <svg viewBox={`0 0 ${width} ${height}`} className="km-chart" role="img" aria-label="Kaplan-Meier survival curve">
      {[0,0.25,0.5,0.75,1].map(v=><g key={v}>
        <line x1={left} x2={width-right} y1={y(v)} y2={y(v)} className="gridline"/>
        <text x={left-10} y={y(v)+4} textAnchor="end" className="axis-label">{v.toFixed(2)}</text>
      </g>)}
      {[0,0.25,0.5,0.75,1].map(v=>{
        const t=maxTime*v;
        return <g key={v}>
          <line x1={x(t)} x2={x(t)} y1={top} y2={height-bottom} className="gridline vertical"/>
          <text x={x(t)} y={height-bottom+24} textAnchor="middle" className="axis-label">{t.toFixed(0)}</text>
        </g>
      })}
      <line x1={left} x2={left} y1={top} y2={height-bottom} className="axis"/>
      <line x1={left} x2={width-right} y1={height-bottom} y2={height-bottom} className="axis"/>
      <text x={18} y={height/2} transform={`rotate(-90 18 ${height/2})`} className="axis-title">Survival probability</text>
      <text x={width/2} y={height-10} textAnchor="middle" className="axis-title">Time</text>

      {groups.map((g,i)=>{
        const color=palette[i%palette.length];
        return <g key={g.group}>
          <path d={ciPath(g.timeline)} fill={color} opacity="0.10"/>
          <path d={stepPath(g.timeline)} fill="none" stroke={color} strokeWidth="3"/>
          {g.censored_times.map((t,j)=>{
            const sy=survivalAt(g.timeline,t);
            return <g key={j} stroke={color} strokeWidth="2">
              <line x1={x(t)-4} x2={x(t)+4} y1={y(sy)} y2={y(sy)}/>
              <line x1={x(t)} x2={x(t)} y1={y(sy)-4} y2={y(sy)+4}/>
            </g>
          })}
        </g>
      })}
    </svg>
    <div className="legend">
      {groups.map((g,i)=><span key={g.group}><i style={{background:palette[i%palette.length]}}/> {g.group}</span>)}
    </div>
  </div>
}

export function App(){
  const [token,setToken]=useState(localStorage.getItem("token") ?? "");
  const [email,setEmail]=useState("demo@example.com");
  const [password,setPassword]=useState("password123");
  const [domain,setDomain]=useState<Domain>("generic");
  const [rows,setRows]=useState<Record<string,unknown>[]>([]);
  const [headers,setHeaders]=useState<string[]>([]);
  const [timeCol,setTimeCol]=useState("");
  const [eventCol,setEventCol]=useState("");
  const [groupCol,setGroupCol]=useState("");
  const [covariates,setCovariates]=useState<string[]>([]);
  const [seed,setSeed]=useState(12345);
  const [result,setResult]=useState<AnalysisResponse|null>(null);
  const [error,setError]=useState("");
  const [projects,setProjects]=useState<any[]>([]);
  const [projectName,setProjectName]=useState("New project");
  const [selectedProject,setSelectedProject]=useState<number|null>(null);
  const [jobs,setJobs]=useState<any[]>([]);
  const authHeaders: Record<string,string> = token ? {Authorization:`Bearer ${token}`} : {};

  async function auth(mode:"register"|"login"){
    setError("");
    try{
      const r=await fetch(`${apiBase}/auth/${mode}`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({email,password})});
      const b=await r.json();
      if(!r.ok) throw new Error(b.detail ?? "auth failed");
      localStorage.setItem("token",b.access_token); setToken(b.access_token);
    }catch(e){setError(e instanceof Error?e.message:String(e))}
  }

  async function loadProjects(){
    if(!token) return;
    const r=await fetch(`${apiBase}/projects`,{headers:authHeaders});
    if(r.ok) setProjects(await r.json());
  }
  async function loadJobs(){
    if(!token) return;
    const r=await fetch(`${apiBase}/jobs`,{headers:authHeaders});
    if(r.ok) setJobs(await r.json());
  }
  useEffect(()=>{loadProjects();loadJobs()},[token]);

  function loadCsv(file:File){
    Papa.parse<Record<string,unknown>>(file,{header:true,dynamicTyping:true,skipEmptyLines:true,complete:r=>{
      const hs=r.meta.fields ?? [];
      setRows(r.data);setHeaders(hs);
      setTimeCol(hs.find(h=>/time|life|duration|days/i.test(h)) ?? hs[0] ?? "");
      setEventCol(hs.find(h=>/event|dead|death|status|churn|failure/i.test(h)) ?? hs[1] ?? "");
      setGroupCol(hs.find(h=>/group|cohort|arm|plan|type/i.test(h)) ?? "");
      setResult(null);
    }});
  }

  const payload={records:rows,time_col:timeCol,event_col:eventCol,group_col:groupCol||null,covariates,seed};

  async function run(){
    setError("");setResult(null);
    try{
      const res=await fetch(`${apiBase}/api/analyze`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
      const b=await res.json();
      if(!res.ok) throw new Error(b.detail ?? "analysis failed");
      setResult(b);
    }catch(e){setError(e instanceof Error?e.message:String(e))}
  }

  async function saveProject(){
    if(!token) return setError("Login required");
    const body={name:projectName,domain,config:{timeCol,eventCol,groupCol,covariates,seed},data:rows};
    const r=await fetch(`${apiBase}/projects`,{method:"POST",headers:{...authHeaders,"Content-Type":"application/json"},body:JSON.stringify(body)});
    if(r.ok){const b=await r.json();setSelectedProject(b.id);await loadProjects()}
  }

  async function createJob(){
    if(!token) return setError("Login required");
    const q=selectedProject?`?project_id=${selectedProject}`:"";
    const r=await fetch(`${apiBase}/jobs${q}`,{method:"POST",headers:{...authHeaders,"Content-Type":"application/json"},body:JSON.stringify(payload)});
    if(r.ok) await loadJobs();
  }

  const summary=useMemo(()=>!result?[]:[
    ["N",result.n],["Events",result.events],["Censored",result.censored],
    ["Log-rank p",result.logrank_p==null?"-":result.logrank_p.toFixed(4)]
  ],[result]);

  return <div className="app">
    <header><h1>Time-to-Event Analysis Platform v14</h1><p>Survival + Reliability Analysis Workbench</p></header>
    <main>
      <section className="card">
        <h2>Account</h2>
        {!token?<div className="grid"><input value={email} onChange={e=>setEmail(e.target.value)}/><input value={password} onChange={e=>setPassword(e.target.value)} type="password"/><button onClick={()=>auth("register")}>Register</button><button onClick={()=>auth("login")}>Login</button></div>:<div className="controls"><span>Authenticated</span><button onClick={()=>{localStorage.removeItem("token");setToken("")}}>Logout</button></div>}
      </section>

      <section className="card">
        <h2>Project</h2>
        <div className="grid"><input value={projectName} onChange={e=>setProjectName(e.target.value)}/><button onClick={saveProject}>Save project</button><select value={selectedProject??""} onChange={e=>setSelectedProject(e.target.value?Number(e.target.value):null)}><option value="">No project</option>{projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select><button onClick={createJob}>Queue analysis job</button></div>
      </section>

      <section className="card">
        <h2>Domain</h2>
        <select value={domain} onChange={e=>setDomain(e.target.value as Domain)}>{Object.entries(presets).map(([k,v])=><option key={k} value={k}>{v.label}</option>)}</select>
        <p className="muted">{presets[domain].hint}</p>
      </section>

      <section className="card">
        <h2>CSV</h2>
        <input type="file" accept=".csv,text/csv" onChange={e=>e.target.files?.[0]&&loadCsv(e.target.files[0])}/>
        <p className="muted">{rows.length?`${rows.length} rows loaded`:"No data"}</p>
      </section>

      <section className="card">
        <h2>Mapping</h2>
        <div className="grid">
          <label>Time<select value={timeCol} onChange={e=>setTimeCol(e.target.value)}>{headers.map(h=><option key={h}>{h}</option>)}</select></label>
          <label>Event<select value={eventCol} onChange={e=>setEventCol(e.target.value)}>{headers.map(h=><option key={h}>{h}</option>)}</select></label>
          <label>Group<select value={groupCol} onChange={e=>setGroupCol(e.target.value)}><option value="">None</option>{headers.map(h=><option key={h}>{h}</option>)}</select></label>
          <label>Seed<input type="number" value={seed} onChange={e=>setSeed(Number(e.target.value))}/></label>
        </div>
        <h3>Covariates</h3>
        <div className="chips">{headers.filter(h=>![timeCol,eventCol,groupCol].includes(h)).map(h=><label className="chip" key={h}><input type="checkbox" checked={covariates.includes(h)} onChange={e=>setCovariates(v=>e.target.checked?[...v,h]:v.filter(x=>x!==h))}/>{h}</label>)}</div>
        <button className="primary" disabled={rows.length<2||!timeCol||!eventCol} onClick={run}>Analyze now</button>
        {error&&<p className="error">{error}</p>}
      </section>

      {result&&<>
        <section className="card">
          <h2>Analysis summary</h2>
          <div className="stats">{summary.map(([k,v])=><div className="stat" key={String(k)}><span>{k}</span><b>{String(v)}</b></div>)}</div>
        </section>

        <section className="card">
          <h2>Kaplan–Meier</h2>
          <p className="muted">Step curve, 95% CI band and censor marks (+).</p>
          <KMChart result={result}/>
          <table><thead><tr><th>Group</th><th>N</th><th>Events</th><th>Median</th></tr></thead><tbody>{result.km.map(g=><tr key={g.group}><td>{g.group}</td><td>{g.n}</td><td>{g.events}</td><td>{g.median??"-"}</td></tr>)}</tbody></table>
        </section>

        <section className="card">
          <h2>Number at risk</h2>
          {result.km.map(g=><div key={g.group} className="risk-block"><h3>{g.group}</h3><div className="table-scroll"><table><thead><tr>{g.risk_table.map((r,i)=><th key={i}>{r.time.toFixed(0)}</th>)}</tr></thead><tbody><tr>{g.risk_table.map((r,i)=><td key={i}>{r.at_risk}</td>)}</tr></tbody></table></div></div>)}
        </section>

        <section className="card">
          <h2>Cox proportional hazards</h2>
          <table><thead><tr><th>Variable</th><th>HR</th><th>95% CI</th><th>p</th></tr></thead><tbody>{result.cox.length?result.cox.map(r=><tr key={r.variable}><td>{r.variable}</td><td>{r.hazard_ratio.toFixed(3)}</td><td>{r.ci_lower_95.toFixed(3)} – {r.ci_upper_95.toFixed(3)}</td><td>{r.p_value.toFixed(4)}</td></tr>):<tr><td colSpan={4}>No Cox model</td></tr>}</tbody></table>

          <h3>PH assumption diagnostic</h3>
          <p className="muted">Schoenfeld-residual based test. p &lt; 0.05 flags a possible PH violation.</p>
          <table><thead><tr><th>Variable</th><th>p</th><th>Status</th></tr></thead><tbody>{result.ph_assumption.length?result.ph_assumption.map(r=><tr key={r.variable}><td>{r.variable}</td><td>{r.p_value==null?"-":r.p_value.toFixed(4)}</td><td>{r.passes_0_05==null?"Check":r.passes_0_05?"PASS":"REVIEW"}</td></tr>):<tr><td colSpan={3}>No diagnostic</td></tr>}</tbody></table>
        </section>

        <section className="card">
          <h2>Weibull AFT</h2>
          <p className="muted">Time ratio &gt; 1 indicates longer expected event time; &lt; 1 indicates shorter expected event time.</p>
          <table><thead><tr><th>Variable</th><th>Time ratio</th><th>95% CI</th><th>p</th></tr></thead><tbody>{result.weibull_aft.length?result.weibull_aft.map(r=><tr key={r.variable}><td>{r.variable}</td><td>{r.time_ratio==null?"-":r.time_ratio.toFixed(3)}</td><td>{r.ci_lower_95==null?"-":`${r.ci_lower_95.toFixed(3)} – ${r.ci_upper_95?.toFixed(3)}`}</td><td>{r.p_value==null?"-":r.p_value.toFixed(4)}</td></tr>):<tr><td colSpan={4}>No AFT model</td></tr>}</tbody></table>
        </section>

        <section className="card">
          <h2>Competing risks</h2>
          <p className="muted">If the event column contains multiple positive cause codes, cumulative incidence is estimated with Aalen–Johansen.</p>
          {result.competing_risks.length ? result.competing_risks.map(cr=>{
            const last=cr.timeline.at(-1);
            return <div className="risk-block" key={cr.cause}>
              <h3>Cause {cr.cause}</h3>
              <p>Final cumulative incidence: <b>{last?last.cumulative_incidence.toFixed(3):"-"}</b></p>
            </div>
          }) : <p className="muted">No competing event causes detected.</p>}
        </section>

        <section className="card guide-card">
          <h2>Analysis guide</h2>
          <p className="muted">Rule-based guidance. Statistical values are computed by lifelines, not by an LLM.</p>
          <ul>{result.recommendations.map((r,i)=><li key={i}>{r}</li>)}</ul>
        </section>
      </>}

      <section className="card"><h2>Analysis jobs</h2><button onClick={loadJobs}>Refresh jobs</button><table><thead><tr><th>ID</th><th>Project</th><th>Status</th><th>Created</th></tr></thead><tbody>{jobs.map(j=><tr key={j.id}><td>{j.id}</td><td>{j.project_id??"-"}</td><td>{j.status}</td><td>{String(j.created_at)}</td></tr>)}</tbody></table></section>
    </main>
  </div>
}
