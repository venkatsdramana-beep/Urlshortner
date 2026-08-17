# Captured Scenario Run IDs (for evidence / re-querying against the orchestrator API)

| Scenario | run_id | Status |
|---|---|---|
| Greenfield  | d12eb6c0-368c-4e42-abbb-dad9c6bd4d75 | COMPLETED |
| Brownfield  | 84af80ab-242b-4dc6-9d90-524e9671bd59 | COMPLETED |
| Ambiguous   | e47bd737-a64c-4a68-a780-418856d30668 | COMPLETED |
| Forced failure -> retry -> rollback (reliability demo) | 069add28-3ef8-485b-b708-ca3421bf760f | ROLLED_BACK |
| Rejected approval gate (reliability demo) | eea46130-a5e5-483d-8f00-4d507836eada | ROLLED_BACK |

Query any of these against the running orchestrator, e.g.:
```
curl http://localhost:8000/runs/d12eb6c0-368c-4e42-abbb-dad9c6bd4d75
curl http://localhost:8000/runs/d12eb6c0-368c-4e42-abbb-dad9c6bd4d75/audit
curl http://localhost:8000/runs/d12eb6c0-368c-4e42-abbb-dad9c6bd4d75/metrics
```
