// Phase 0 baseline Neo4j constraints. Phase 1 swap: real Neo4j driver.

CREATE CONSTRAINT device_hostname IF NOT EXISTS
  FOR (d:Device) REQUIRE d.hostname IS UNIQUE;

CREATE CONSTRAINT site_id IF NOT EXISTS
  FOR (s:Site) REQUIRE s.id IS UNIQUE;

CREATE CONSTRAINT customer_id IF NOT EXISTS
  FOR (c:Customer) REQUIRE c.id IS UNIQUE;

CREATE CONSTRAINT service_id IF NOT EXISTS
  FOR (s:Service) REQUIRE s.id IS UNIQUE;

CREATE INDEX device_role IF NOT EXISTS
  FOR (d:Device) ON (d.role);

CREATE INDEX device_site IF NOT EXISTS
  FOR (d:Device) ON (d.site_id);

CREATE INDEX device_vendor IF NOT EXISTS
  FOR (d:Device) ON (d.vendor);
