# Topology Types

Supported network topology patterns and where each is used.

---

## Backbone — Partial mesh

**Used by**: Tier-1 inter-site connectivity

```
        PAR ─────── LON
        ╱  ╲       ╱  ╲
       ╱    ╲     ╱    ╲
      AMS─── FRA─── MUC
       ╲    ╱     ╲    ╱
        ╲  ╱       ╲  ╱
        MAD ─────── NYC
```

- Roughly N(N-1)/2 paths possible, actual count ~3N (cost-driven)
- Each pair of major sites connects via 2-3 backbone links for redundancy
- ECMP (Equal-Cost Multi-Path) where parallel links exist
- ISIS/OSPF metrics chosen to prefer geographically shortest path

---

## Metro — Hub-spoke with rings

**Used by**: Tier-2 metro POP internal layout

```
              PE-01
            ╱   │   ╲
        CE-01  CE-02  CE-03
          │     │     │
        SDWAN SDWAN  SDWAN
        (branch) (branch) (branch)
```

- PE routers as hub
- CE routers as spokes (operator-managed)
- SD-WAN edges hang off CE per customer branch
- Aggregation switches in front of CE for L2 fan-out

---

## 5G Core — Service mesh

**Used by**: 5G core sites (3GPP TS 23.501 SBA)

```
        ┌─────────────────────────────────┐
        │           NRF (registry)         │
        │      All NFs discover via NRF    │
        └─────────────────────────────────┘
              ▲    ▲    ▲    ▲    ▲    ▲
              │    │    │    │    │    │
           AMF─SMF─UPF─NSSF─AUSF─UDM
              │    │    │              │
              N11  N4   N22            N8
              │    │    │              │
           PCF─UDR
```

- Service-based interfaces (N1, N2, N3, N4, N6, N7, N8, N11, N12, N14, N15, N22)
- NRF is the registry every NF queries
- AMF is the control-plane hub (handles UE registration, mobility)
- UPF handles user-plane forwarding (data path)
- Each NF has multiple instances for HA (modelled by 2-3 instances per type per site)

---

## Data Centre — Leaf-Spine (Clos)

**Used by**: Inside larger sites where DC fabric needed

```
        Spine-01   Spine-02   Spine-03   Spine-04
            │       │           │           │
       ┌────┼───────┼───────────┼───────────┼────┐
       │    │       │           │           │    │
     Leaf-01 Leaf-02 Leaf-03 Leaf-04 Leaf-05 Leaf-06
        │     │       │       │       │       │
       Hosts/VNFs
```

- Every leaf connects to every spine
- ECMP across spines for load balancing
- Used inside 5G core sites and metro POPs hosting VNFs

---

## SD-WAN — Hub-spoke overlay

**Used by**: SD-WAN customer connectivity

```
        SDWAN-Hub (at metro POP)
            ▲
            │  IPsec / overlay tunnels
            │
         ┌──┼──┐
         │  │  │
       Branch-01  Branch-02  Branch-03
       (SDWAN-Edge per branch)
```

- Branch SD-WAN edges form encrypted tunnels to the operator's hub
- Multiple hubs per region for resilience
- Branches can also form mesh links to each other for direct site-to-site
- Underlay can be MPLS, broadband, or 5G — abstracted in the sim

---

## Optical — Ring

**Used by**: Inter-site optical transport and metro DWDM

```
          ROADM-PAR
         ╱        ╲
     ROADM-LON   ROADM-FRA
        │          │
     ROADM-AMS   ROADM-MUC
         ╲        ╱
          ROADM-MAD
```

- Bidirectional ring with multiplexed wavelengths
- Each ROADM can add/drop wavelengths locally
- Faults: optical loss, amplifier failure, wavelength drift
- Protection switching for critical wavelengths

---

## Customer service paths

Each service has:
- A `primary_path`: ordered list of devices it transits
- An optional `backup_path`: alternate route if primary fails
- Path computed using ISIS/OSPF/BGP routing decisions, not manually assigned

Example for a VPN service:
```
Customer-A-Branch (SDWAN-Edge)
    ↓ overlay tunnel
SDWAN-Hub (metro POP)
    ↓
PE-Ingress (metro)
    ↓ MPLS LSP
P-Router-1 (backbone)
    ↓
P-Router-2 (backbone)
    ↓
PE-Egress (metro)
    ↓
Customer-A-DataCentre (CE)
```

---

## Topology generation algorithm

1. Read site list with tier, region, coordinates
2. For each Tier-1 site: place P routers, RR, ROADM per `roles.py` policy
3. For each Tier-2 site: place PE, CE, AGG_SW, FW per policy
4. For 5G sites: place AMF/SMF/UPF/NSSF/AUSF/UDM/UDR/PCF/NRF
5. Connect Tier-1 sites in partial mesh
6. Connect Tier-2 sites to nearest 2 Tier-1 backbone POPs (dual-homed)
7. Connect 5G core sites to nearest backbone POP
8. Within each site: full mesh between same-role devices, hub-spoke between PE↔CE
9. Place ROADM ring inside large sites
10. Generate SD-WAN branches per customer (~700 branches across the fleet)
11. Allocate IPs, BGP AS numbers, ISIS metrics, OSPF costs
12. Persist as TMF-639 manifest

Generation is fully deterministic from a seed. Same seed → same topology.

---

## Customer attachment patterns

| Pattern | Description |
|---|---|
| **Single-homed CE** | Customer connects to one PE via one CE |
| **Dual-homed CE** | Customer CE connects to two PEs at the same site |
| **Multi-homed customer** | Customer has CEs in multiple metros for geographic redundancy |
| **SD-WAN branch** | Customer branch connects via SD-WAN edge to operator hub |
| **5G slice subscriber** | Customer attaches via dedicated 5G slice (AMF/SMF assignment) |

---

## What is NOT in topology scope

- 4G/LTE (no eNB, MME, SGW, PGW, HSS)
- 3G/2G legacy
- Microwave backhaul (modelled as opaque link)
- Satellite backhaul
- IoT-specific RAN protocols (LPWAN, NB-IoT)
- DCI (data centre interconnect) below the optical layer

---

## Scale numbers per topology type

| Topology | Count |
|---|---|
| Backbone mesh links | ~80 |
| Metro hub-spoke trees | ~30 |
| 5G service meshes | ~8 |
| Leaf-spine fabrics | 24 (8 at 5G core sites + 16 selected Tier-2 metros per ADR-0017) |
| SD-WAN hub-spoke overlays | ~20 hubs, ~700 branches |
| Optical rings | ~10 |
