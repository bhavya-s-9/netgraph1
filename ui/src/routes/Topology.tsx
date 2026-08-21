import { PageHeader } from '../components/shell/PageHeader';
import { TopologyCanvas } from '../components/topology/TopologyCanvas';

export function TopologyPage() {
  return (
    <>
      <PageHeader
        crumb={['Network', 'Topology']}
        title="Topology"
        subtitle="56 cities, 265 inter-city corridors. Click a city for the device-level drill-down."
      />
      <div className="ng-pagebody">
        <TopologyCanvas />
      </div>
    </>
  );
}
