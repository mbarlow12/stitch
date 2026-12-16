from .ogsi.visibility import SOURCE_READ_PERMISSIONS, SOURCE_READ_PREFIX

RESOURCE_READ = "resource:read"
RESOURCE_WRITE = "resource:write"

SOURCE_READ_ANY = f"{SOURCE_READ_PREFIX}*"
SOURCE_WRITE = "source:write"

MERGE_CANDIDATE_READ = "merge-candidate:read"
MERGE_CANDIDATE_CREATE = "merge-candidate:create"
MERGE_CANDIDATE_REVIEW = "merge-candidate:review"

SERVICE_ENTITY_LINKAGE_RUN = "service:entity-linkage:run"
SERVICE_LLM_SUGGEST = "service:llm:suggest"

ALL_PERMISSIONS: frozenset[str] = frozenset(
    {
        RESOURCE_READ,
        RESOURCE_WRITE,
        *SOURCE_READ_PERMISSIONS,
        SOURCE_WRITE,
        MERGE_CANDIDATE_READ,
        MERGE_CANDIDATE_CREATE,
        MERGE_CANDIDATE_REVIEW,
        SERVICE_ENTITY_LINKAGE_RUN,
        SERVICE_LLM_SUGGEST,
    }
)
