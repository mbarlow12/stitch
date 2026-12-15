# Stitch API v2 endpoint plan

First cover the workflows available in v1. Then add shortcuts for common tasks. This plan incorporates the decisions made while reviewing [API_REDESIGN.md](API_REDESIGN.md) and the [v2 draft](deployments/api/src/stitch/api/v2/). It covers the API, not database changes.

`R` means `/<restype>`, for example `/oil-gas-fields`. The draft mounts it at `/v2/oil-gas-fields`; v1 uses `/api/v1/oil-gas-fields`. Paths below omit the version and trailing slash. In v1, `S` means `/oil-gas-field-sources` and `C` means `R/merge-candidates`.

**Copy** means the v1 request and response can carry over. **Adapt** means reuse existing work with a change in behavior or shape. **New** means there is no equivalent v1 operation. The draft column distinguishes work already started from empty routes (stubs) and routes not yet added.

## Rules for all routes

- Use integer IDs in paths, query strings, requests and responses. Use `GET` with query parameters for all searches and filters.
- Create or change one resource, source or merge at a time. No collection-wide updates or bulk creates. One merge can contain several resource IDs, and one request can attach several sources to one resource.
- Sources cannot be edited. A resource can gain new sources or existing sources with no membership records. Never attach an existing source that already has a membership. Clients can reorder sources for a field but cannot directly overwrite resolved values.
- Give each source a visibility value. A sector-specific adapter translates the caller's permissions or other user data into the values they can see. Use that result instead of treating oil and gas source names as permissions in shared code. Apply visibility before choosing field values, computing filter options, comparing resources or generating suggestions. Check permission to perform the operation separately.
- Resource and source searches are paginated: `items`, `total_count`, `page`, `page_size` and `total_pages`. Include `filter_options` with every resource and source search. Merge lists return all results without paging or server-side filters.

## First priority: v1 workflows

### Read and edit resources

Compare [the v1 resource router](deployments/api/src/stitch/api/routers/oil_gas_fields.py) with [the v2 resource router](deployments/api/src/stitch/api/v2/routers/_oil_gas_fields.py).

| Endpoint | Draft | What to do |
| --- | --- | --- |
| `GET R` | Started | **Adapt** v1 `GET R` and `GET R/filter-options`. Keep search, filters, source selection, sorting and paging. Each item has `id`, `data` and `provenance` (which source supplied each field). Include `filter_options` on the page, as the draft does. |
| `GET R/{id}` | Started | **Adapt** v1 `GET R/{id}/detail`. Use `get_resolved` instead of the draft's `get` so an old ID returns the current top-level resource. If the ID changed, include the original `requested_resource_id`. Extend `OGFieldDetailView` with the full visible source order for each field, not just the winning source. |
| `POST R` | Stub | **Adapt** v1 `POST R`. For ordinary creation, accept one resource with `source_data`. For merge approval, accept `constituents` and optional `review_notes`. Both paths return the newly created resource, not a merge. See the approval steps below. |
| `PATCH R/{id}` | Stub | **Adapt** v1 source attachment and `PUT R/{id}/fields/{field}/sources/priority`. Accept source additions or a change to field priority. Leave unrelated fields alone and return the same detail view as `GET R/{id}`. Reordering requires read access to every source. Reuse `set_field_source_priority` validation: every eligible source ID exactly once. |
| `POST R/{id}/sources` | Missing | **Adapt** v1 `create_and_attach_source`. Accept one or more new sources or existing source IDs. Check that each existing source has no membership records before attaching it. Do not edit sources or attach them to an already merged resource. Return the same object containing a list of visible source views as `GET R/{id}/sources`, even for one attachment. |
| `GET R/{id}/suggest` | Stub | **Adapt** v1 `?field=…` to accept one or more attributes. With no selection, consider all supported fields for missing values. Reuse `llm.og_suggest_missing_field_values`. Use one response format with attribution regardless of how many attributes were requested. This call never saves data. |

**Field priority in resource detail:** Keep the list item's `id`, `data` and winning-source information, plus visible `source_data`. Reuse the v1 field read's ordered values, source IDs, priorities and override flags so clients can submit a revised order without a separate field request. The order can live in an expanded `provenance` or a separate `priorities` field; the name is not settled.

### Read and create sources

Move [the v1 source routes](deployments/api/src/stitch/api/routers/oil_gas_field_sources.py) under [the v2 resource type](deployments/api/src/stitch/api/v2/routers/_sources.py). These routes cover sources across the type, not just those on one resource.

| Endpoint | Draft | What to do |
| --- | --- | --- |
| `GET R/sources` | Stub | **Adapt** v1 `GET S`. Keep search, filters, sorting and paging of visible source views. Include `filter_options` alongside the results on every page. Keep raw source records out of the list. |
| `GET R/sources/{id}` | Stub | **Adapt** v1 `GET S/{id}` and `GET S/{id}/detail`. Return the source view by default. An optional query parameter includes the original `source_record` JSON. Return 404 for a missing or hidden source. |
| `POST R/sources` | Stub | **Copy** v1 `POST S` despite its deprecation. Create one standalone source from its `source` key, field values and required `source_record` (producer, observation time and payload). Return a saved view without the raw record. The client can later attach it by ID while it has no membership records. |

### Propose, review and apply merges

Map v1 `C` routes to [the v2 merge router](deployments/api/src/stitch/api/v2/routers/_merges.py). Use **`PENDING`, `APPROVED` and `DENIED`** in requests, responses and counts. Replace the draft's `pending` and `complete` in [v2/entities.py](deployments/api/src/stitch/api/v2/entities.py). Do not expose `merged_resource_id` on the merge; approval returns the new resource directly.

| Endpoint | Draft | What to do |
| --- | --- | --- |
| `GET R/merges` | Stub | **Adapt** v1 `GET C`. Return the entire list in one response, including group display names and `status_counts`. The list is small enough for the frontend to search, filter and sort. Do not use the v1 page or require filter options. |
| `GET R/merges/{id}` | Stub | **Adapt** v1 `GET C/{id}`. Return the member IDs, status, name, review notes and audit details. Include `compare` by default: each field, whether the values match, and the visible values with resource ID, source and priority. |
| `GET R/merges/suggest` | Stub | **Adapt** the preview half of v1 `POST C/link-all?apply_merges=false`. Reuse `link_actions.match` to group visible matches by name and country and respect prior denials. Omit groups already in an existing merge instead of returning them with a skipped count. Do not write anything. |
| `POST R/merges` | Stub | **Adapt** v1 `POST C`. Accept one group of `resource_ids`, create one pending proposal and return it. Require at least two distinct, existing, unmerged resources and reject duplicate groups. The draft `MergeCreate` lacks the v1 minimum. This replaces the write half of `link-all`: clients submit each chosen group separately. |
| `PATCH R/merges/{id}` | Stub | **Adapt** v1 `POST C/{id}/deny`. Only allow changing a pending proposal to `DENIED` with optional `review_notes`. Reuse `deny_merge_candidate` and return the updated merge. No approval, membership changes or notes-only edits here. |

**Approval moves from v1 `POST C/{id}/approve` to `POST R`.**

1. When the request supplies `constituents`, check review permission and find a pending proposal for that exact group of IDs. Do not fall back to ordinary creation if there is no match.
2. Reuse `approve_merge_candidate` to combine the members, mark the proposal `APPROVED`, record the reviewer and optional `review_notes`, and update overlapping pending proposals. Old resource IDs must resolve to the new resource.
3. Return the newly created resource. The v1 approval action returns a merge view, so its response cannot be copied as-is. Keep enough information to find the producing merge via `GET R/{id}/merges` without adding a result ID to the public merge response.

## Next priority: workflow shortcuts and new edits

| Endpoint | Draft | What to do |
| --- | --- | --- |
| `GET R/{id}/sources` | Stub | **Adapt** `source_data` from resource detail. Return an object containing a list of visible source views, not a paginated search result. |
| `GET R/{id}/merges` | Missing | **Adapt** the merge list. Include both proposals that list this resource as an input and the merge that produced it. |
| `POST R/{id}/merges` | Missing | **Adapt** `POST R/merges`. The body contains only the other IDs. Add the path ID, validate the whole group, create one pending proposal and return it. |
| `PUT R/merges/{id}` | Stub | **New.** A reviewer can replace the entire member list only while the proposal is pending. Apply the same group checks as creation. Keep reviewer identity and timestamps server-assigned. |

## Routes to leave out

- Remove the draft stubs for `PUT R/{id}`, all four `R/{id}/fields…` routes, and `PUT` and `PATCH` on `R/sources/{id}`. Priority changes belong on `PATCH R/{id}`.
- Do not add `QUERY`, collection `PATCH`, bulk creation, scoring, standalone resource comparison, or nested source and merge suggestion routes. Keep comparison on merge detail and suggestions on `GET R/{id}/suggest` and `GET R/merges/suggest`.
- Do not carry over separate `/detail`, `/filter-options`, `/link-all`, `/approve` or `/deny` routes into v2. Their replacements are above. This does not remove any v1 routes.

## Checks before release

- Verify the public prefix and trailing slash convention. Register literal paths before `/{id}` so `/merges/suggest` reaches the merge router. Allow browser `PATCH` requests in [middleware.py](deployments/api/src/stitch/api/middleware.py). Check the mounted v2 OpenAPI schema and generated clients against the agreed requests and responses.
- Check the shared page model against v1: the resource query now returns items, count and options, but the v1 route still expects two values. Verify that resource and source pages each return `filter_options` based on data visible to the caller. Merge lists remain unpaginated and omit `filter_options`.
- Use the [v1 route tests](deployments/api/tests/routers/) to check visibility, old IDs, priority order and review. Verify that restricted users cannot reorder sources, an unattached source can be attached only once, and both attachment and retrieval return the same list shape.
- Check that suggestions never write, a proposal cannot be approved twice, approval and denial retain optional notes, and denied or already proposed groups do not reappear in suggestions. Verify the complete merge list includes results beyond the old page limit.
