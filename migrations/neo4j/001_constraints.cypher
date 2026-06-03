// NetGraph Neo4j base constraints + indexes.
// Per `docs_netgraph/04-data_model.md` + `04-tenant_propagation.md`.

CREATE CONSTRAINT device_hostname IF NOT EXISTS FOR (d:Device) REQUIRE d.hostname IS UNIQUE;
CREATE CONSTRAINT site_id IF NOT EXISTS FOR (s:Site) REQUIRE s.id IS UNIQUE;
CREATE CONSTRAINT customer_id IF NOT EXISTS FOR (c:Customer) REQUIRE c.id IS UNIQUE;
CREATE CONSTRAINT service_id IF NOT EXISTS FOR (sv:Service) REQUIRE sv.id IS UNIQUE;

CREATE INDEX device_role IF NOT EXISTS FOR (d:Device) ON (d.role);
CREATE INDEX device_site IF NOT EXISTS FOR (d:Device) ON (d.site);
CREATE INDEX device_vendor IF NOT EXISTS FOR (d:Device) ON (d.vendor);
CREATE INDEX device_oper IF NOT EXISTS FOR (d:Device) ON (d.oper_status);
CREATE INDEX device_tenant IF NOT EXISTS FOR (d:Device) ON (d.tenant_id);
CREATE INDEX site_tenant IF NOT EXISTS FOR (s:Site) ON (s.tenant_id);
CREATE INDEX customer_tenant IF NOT EXISTS FOR (c:Customer) ON (c.tenant_id);
CREATE INDEX service_tenant IF NOT EXISTS FOR (sv:Service) ON (sv.tenant_id);
