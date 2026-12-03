import { StatusDashboard } from "../components/status-dashboard";
import { loadResults } from "../lib/results";

export default function Page() {
  return <StatusDashboard view={loadResults()} />;
}
