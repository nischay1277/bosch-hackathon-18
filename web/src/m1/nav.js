// Milestone 1 dashboard routes live in the site's hash: #/m1/<openstack|hdfs>/<page>/<arg>
import { navigate } from "../api.js";

export function m1Route() {
  const [, dataset, page, ...rest] = window.location.hash.replace(/^#\/?/, "").split("/");
  return { dataset: dataset === "hdfs" ? "hdfs" : "openstack", page: page || "overview", arg: decodeURIComponent(rest.join("/")) };
}
export const go = (page, arg) => navigate(`/m1/${m1Route().dataset}/${page}${arg ? `/${encodeURIComponent(arg)}` : ""}`);
