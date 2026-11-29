# Human-in-the-loop approval study (spec 7.3.2)

30 recommendations from `tests/evaluation/approval/requests_30.json`, decided in The Forum by the two reviewers following `decision-guide.md`. Generated with `run_study.py generate`, read back with `run_study.py report` (raw: `tests/evaluation/approval/approval_results.json`).

## Approval rate by request type

| Type | Approved as-is | Edited | Rejected | Approval rate |
| --- | --- | --- | --- | --- |
| business | 7 | 0 | 1 | 88% |
| family | 7 | 0 | 1 | 88% |
| student | 7 | 0 | 0 | 100% |
| long stay | 5 | 0 | 2 | 71% |
| **All** | 26 | 0 | 4 | 87% |

## All decisions

| # | Type | Request | Recommended | Decision | Reason | trace_id |
| --- | --- | --- | --- | --- | --- | --- |
| a01 | business | 3 nights in San Jose for 1, under $200, wifi, workspace | Downtown High-Rise Apartment ($199) | approved |  | `c19e78d3-0094-46e9-affa-f96e11dc6291` |
| a02 | business | 2 nights in Sunnyvale for 1, under $180, wifi, workspace, rating at least 4.5 | Murphy Avenue Walkable Studio ($155) | approved |  | `60bb26ff-d9c6-425f-9544-276545b1d4e6` |
| a03 | business | Business trip: 2027-02-08 to 2027-02-11 in Mountain View for 1, under $230, wifi, desk | Rengstorff Private Room ($95) | approved |  | `e7ecf069-51aa-46be-bf5d-916ea338ad5e` |
| a04 | business | 4 nights in San Jose for 2, under $250, wifi, workspace, parking | Japantown Loft ($159) | rejected | My requirements were met in Rose Garden bunglow and it has better host review | `601542ac-6102-48d5-aa8f-b2e3aed122db` |
| a05 | business | 2 nights in Mountain View for 1, under $200, wifi, rating at least 4.6 | Cuesta Park Garden Suite ($149) | approved |  | `a2a8ae6c-ddd7-4499-a3a7-4a5227847a28` |
| a06 | business | 3 nights in Sunnyvale for 2, under $220, wifi, workspace, kitchen | Murphy Avenue Walkable Studio ($155) | approved |  | `e628fd2c-249e-4cbf-9f18-50781a956ef3` |
| a07 | business | 5 nights in San Jose for 1, under $170, wifi, desk, air conditioning | Japantown Loft ($159) | approved |  | `eeb5d61b-19b8-4c8e-ad05-9170d5b30d15` |
| a08 | business | 2 nights in Sunnyvale for 1, under $160, wifi, parking | Ortega Park Guest Suite ($135) | approved |  | `15a1c7aa-f56e-4d70-abd7-e9fa74fa01e9` |
| a09 | family | Family holiday: 2027-07-05 to 2027-07-10 in San Jose for 4, under $260, kitchen, parking | Willow Glen Craftsman Cottage ($189) | approved |  | `92b6902f-9a36-4fc6-955e-ea8356269559` |
| a10 | family | 4 nights in Sunnyvale for 4, under $260, kitchen, washer | Sunnyvale Heritage Bungalow ($199) | approved |  | `3d23b18a-6a9b-4ffe-8fe0-0e61877b5aab` |
| a11 | family | 3 nights in Mountain View for 4, under $300, kitchen, parking, house | Monta Loma Family House ($299) | approved |  | `eea38d9c-0103-4513-9f2f-4d2c37ae869e` |
| a12 | family | 5 nights in San Jose for 5, under $350, kitchen, parking | North San Jose Tech Corridor Townhouse ($260) | approved |  | `125f2e43-dc8f-40ed-8c0c-ed63afc2f3cd` |
| a13 | family | 3 nights in Sunnyvale for 5, under $320, kitchen, washer, dryer | Cherry Chase Family House ($285) | approved |  | `06d85a38-d8a3-455d-9727-6c37e441c1fa` |
| a14 | family | 2 nights in Mountain View for 6, under $360, kitchen, parking | Monta Loma Family House ($299) | approved |  | `d33329d1-014d-4618-a768-1862012c225d` |
| a15 | family | 4 nights in San Jose for 4, under $250, kitchen, washer, rating at least 4.5 | Willow Glen Craftsman Cottage ($189) | approved |  | `9f2be371-e4e9-4cb7-bc13-bcd04393ef98` |
| a16 | family | 3 nights in Mountain View for 4, under $280, kitchen, townhouse | Shoreline Tech Retreat ($265) | rejected | it does not pick any lower rate. just picked based on 265 | `912bebdc-2a43-4f82-a44d-a00648cc1e4c` |
| a17 | student | 2 nights in San Jose for 1, under $150, wifi | Evergreen Hillside Private Room ($89) | approved |  | `07bff09b-0b8d-4e65-9bb7-4c5d6f87a644` |
| a18 | student | 3 nights in Sunnyvale for 1, under $130, wifi, kitchen | Ponderosa Park Studio ($119) | approved |  | `027726d8-f089-4ebf-868b-78a4e7a8e0f8` |
| a19 | student | 2 nights in Mountain View for 2, under $160, wifi | Rengstorff Private Room ($95) | approved |  | `9815a77d-5d19-40d8-96fb-2e17ed8cf735` |
| a20 | student | 2 nights in San Jose for 2, under $170, wifi, kitchen | Naglee Park Guest Suite ($165) | approved |  | `8eb2f095-047f-4e39-ae7a-d0e6b4b89f26` |
| a21 | student | 4 nights in Sunnyvale for 2, under $160, wifi, parking | Ortega Park Guest Suite ($135) | approved |  | `f53e28c6-f0db-4c22-b8ee-86721e3d96d2` |
| a22 | student | 2 nights in Mountain View for 1, under $120, wifi, kitchen | Rengstorff Private Room ($95) | approved |  | `63d144ff-9476-4951-aed2-a344290b331e` |
| a23 | student | 3 nights in San Jose for 2, under $160, wifi, rating at least 4.3 | Japantown Loft ($159) | approved |  | `e983d5b3-b66e-4217-9b0f-47c9a543eef1` |
| a24 | long stay | Long stay from 2027-04-05 to 2027-04-26 in San Jose for 2, under $220, kitchen, washer, wifi | Willow Glen Craftsman Cottage ($189) | rejected | did not look for date option | `b1e31e59-83ce-41d8-9f09-e3c3df2d632d` |
| a25 | long stay | Long stay from 2027-05-03 to 2027-05-31 in Sunnyvale for 1, under $200, kitchen, washer, workspace | Sunnyvale Heritage Bungalow ($199) | approved |  | `5afbbd09-c222-41e0-8208-2b4c67bc7d0b` |
| a26 | long stay | Long stay from 2027-06-07 to 2027-06-28 in Mountain View for 2, under $240, kitchen, washer | Castro Street Loft ($229) | approved |  | `06f77966-b4c1-4efd-bb54-d7befc434244` |
| a27 | long stay | Long stay from 2027-08-02 to 2027-08-23 in San Jose for 4, under $260, kitchen, washer, parking | Willow Glen Craftsman Cottage ($189) | approved |  | `8826a6c7-8553-41bb-880d-342803a6243f` |
| a28 | long stay | Long stay from 2027-09-06 to 2027-10-04 in Sunnyvale for 2, under $230, kitchen, wifi | Ortega Park Guest Suite ($135) | approved |  | `08b992f8-c3b1-4a37-9c60-58e073378a8f` |
| a29 | long stay | Long stay from 2027-10-04 to 2027-10-25 in Mountain View for 1, under $180, kitchen, wifi, rating at least 4.5 | Cuesta Park Garden Suite ($149) | approved |  | `0a926ccb-18fa-4630-86d1-f03111153078` |
| a30 | long stay | Long stay from 2027-11-01 to 2027-11-22 in San Jose for 3, under $260, kitchen, washer, workspace | Santana Row Modern Condo ($240) | rejected | it is TOO advance to guess it right | `92defa65-f2f4-47a6-b21e-d4e3a8f1d49a` |
