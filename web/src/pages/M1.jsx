// Milestone 1 dashboard: the team's OpenStack and HDFS data exploration, shown as built (pages in ../m1/).
import { navigate } from "../api.js";
import { PageHead, Seg } from "../ui.jsx";
import Overview from "../m1/pages/Overview.jsx";
import Explore, { HExplore } from "../m1/pages/Explore.jsx";
import Format from "../m1/pages/Format.jsx";
import Anomalies from "../m1/pages/Anomalies.jsx";
import Lifecycle from "../m1/pages/Lifecycle.jsx";
import Quality from "../m1/pages/Quality.jsx";
import Logs from "../m1/pages/Logs.jsx";
import { HAnomalies, HLogs, HNodes, HOverview, HQuality } from "../m1/pages/Hdfs.jsx";

const Picture = (title, text, src, alt) => () => (
  <div className="stack">
    <PageHead title={title}>{text}</PageHead>
    <div className="card"><img src={src} alt={alt} style={{ width: "100%", display: "block" }} /></div>
  </div>
);
const Pipeline = Picture("Analysis pipeline", "How raw logs become findings. Both datasets go through the same six steps.",
  "/m1/pipeline.svg", "Six steps: collect, parse, group, measure, detect, check.");
const FUNNEL = "How the logs narrow down to real failures, and where things drop out along the way.";

const DATASETS = {
  openstack: {
    name: "OpenStack", sub: "Cloud VMs · 208k lines",
    pages: [
      ["overview", "Overview", Overview], ["format", "Log format", Format], ["explore", "Explore logs", Explore],
      ["funnel", "Funnel", Picture("Funnel analysis", FUNNEL, "/m1/funnel-openstack.svg",
        "OpenStack funnels. 207,820 log lines narrow to 5 slow VMs, of which 4 are confirmed failures.")],
      ["anomalies", "Early anomalies", Anomalies], ["lifecycle", "VM lifecycle", Lifecycle], ["quality", "Data quality", Quality],
      ["logs", "Log explorer", Logs], ["pipeline", "Pipeline", Pipeline],
    ],
  },
  hdfs: {
    name: "HDFS", sub: "Storage cluster · 11.2M lines",
    pages: [
      ["overview", "Overview", HOverview], ["format", "Log format", Format], ["explore", "Explore logs", HExplore],
      ["funnel", "Funnel", Picture("Funnel analysis", FUNNEL, "/m1/funnel-hdfs.svg",
        "HDFS funnels. 11.2 million log lines narrow to 18,848 flagged blocks, of which 16,838 are real failures.")],
      ["anomalies", "Failures", HAnomalies], ["nodes", "DataNodes", HNodes], ["quality", "Data quality", HQuality],
      ["logs", "Log explorer", HLogs], ["pipeline", "Pipeline", Pipeline],
    ],
  },
};

export default function M1({ arg, rest = [] }) {
  const dataset = arg === "hdfs" ? "hdfs" : "openstack";
  const ds = DATASETS[dataset];
  const [id, , Page] = ds.pages.find(([p]) => p === rest[0]) || ds.pages[0];
  const pageArg = decodeURIComponent(rest.slice(1).join("/"));
  return (
    <div className="stack">
      <div className="row" style={{ flexWrap: "wrap", gap: 6, alignItems: "center" }}>
        <span className="small muted" style={{ marginRight: 4 }}>Milestone 1 · data exploration</span>
        <Seg value={dataset} options={Object.entries(DATASETS).map(([v, d]) => ({ value: v, label: d.name }))}
          onChange={(v) => navigate(`/m1/${v}/${id}`)} />
      </div>
      <div className="row" style={{ flexWrap: "wrap", gap: 4 }}>
        {ds.pages.map(([p, label]) => (
          <button key={p} className={`chip ${p === id ? "on" : ""}`} style={p === id ? { background: "var(--ink)", color: "var(--card)" } : undefined}
            onClick={() => navigate(`/m1/${dataset}/${p}`)}>{label}</button>
        ))}
      </div>
      <Page key={dataset + id + pageArg} arg={pageArg} dataset={dataset} />
    </div>
  );
}
