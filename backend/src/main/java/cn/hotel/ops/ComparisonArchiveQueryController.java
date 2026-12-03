package cn.hotel.ops;

import java.time.LocalDate;
import java.util.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

/** Read-only search and explicit old/new comparison for immutable comparison archives. */
@RestController
@RequestMapping("/api/properties/{propertyId}/comparison-archives")
class ComparisonArchiveQueryController {
    private final Access access;
    private final JdbcTemplate db;
    private final ComparisonScopeService scopes;
    private final ObjectMapper json;

    ComparisonArchiveQueryController(Access access, JdbcTemplate db, ComparisonScopeService scopes, ObjectMapper json) {
        this.access = access; this.db = db; this.scopes = scopes; this.json = json;
    }

    @GetMapping
    @Transactional(readOnly = true)
    Map<String,Object> search(@PathVariable UUID propertyId,
                              @RequestParam(defaultValue = "") String q,
                              @RequestParam(defaultValue = "0") int offset,
                              @RequestParam(defaultValue = "20") int limit) {
        var current = access.scope(propertyId); current.requireCatalogAdmin();
        if (offset < 0 || offset > 10000 || limit < 1 || limit > 100)
            throw ApiException.invalid("每页1至100条，起点0至10000");
        StringBuilder sql = new StringBuilder("SELECT a.id AS archive_id,s.id AS id,a.scope_id,a.created_at,a.created_by,a.note,a.scope_version,a.evidence_sha256,a.payload_sha256,a.html_sha256,s.code AS scope_code,s.name AS scope_name,s.criteria,s.source_reference,s.start_date,s.end_date,s.status,s.status AS scope_status,s.version,s.version AS scope_current_version,u.display_name AS creator_name FROM comparison_archives a JOIN comparison_scopes s ON s.tenant_id=a.tenant_id AND s.id=a.scope_id JOIN app_users u ON u.tenant_id=a.tenant_id AND u.id=a.created_by WHERE a.tenant_id=? AND EXISTS (SELECT 1 FROM comparison_scope_members own WHERE own.scope_id=a.scope_id AND own.property_id=?) AND NOT EXISTS (SELECT 1 FROM comparison_scope_members member WHERE member.scope_id=a.scope_id AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.tenant_id=member.tenant_id AND m.property_id=member.property_id AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))) ");
        List<Object> args = new ArrayList<>(List.of(current.actor().tenantId(), propertyId, current.actor().id()));
        String needle = q == null ? "" : q.trim();
        if (!needle.isEmpty()) {
            if (needle.length() > 100) throw ApiException.invalid("检索文字最多100个字符");
            sql.append("AND (s.code ILIKE ? OR s.name ILIKE ? OR a.note ILIKE ? OR u.display_name ILIKE ?) ");
            String pattern = "%" + needle + "%"; args.add(pattern); args.add(pattern); args.add(pattern); args.add(pattern);
        }
        sql.append("ORDER BY a.created_at DESC,a.id LIMIT ? OFFSET ?"); args.add(limit + 1); args.add(offset);
        var rows = db.queryForList(sql.toString(), args.toArray());
        boolean more = rows.size() > limit; if (more) rows = rows.subList(0, limit);
        for (var row : rows) {
            String state = "CLOSED";
            if ("APPROVED".equals(row.get("scope_status"))) {
                try { state = String.valueOf(scopes.status(row).get("state")); } catch (ApiException ignored) { state = "STALE"; }
            }
            row.put("input_state", state);
        }
        return Map.of("records", rows, "hasMore", more, "query", needle);
    }

    @GetMapping("/{archiveId}/compare")
    Map<String,Object> compare(@PathVariable UUID propertyId, @PathVariable UUID archiveId,
                               @RequestParam UUID otherArchiveId) {
        if (archiveId.equals(otherArchiveId)) throw ApiException.invalid("请选择两份不同的留档");
        return scopes.write(() -> {
            var old = archive(archiveId); var newer = archive(otherArchiveId);
            if (!Objects.equals(old.get("scope_id"), newer.get("scope_id")))
                throw ApiException.conflict("只能核对同一门店范围的两份留档");
            UUID scopeId = (UUID) old.get("scope_id"); authorize(propertyId, scopeId);
            JsonNode oldJson = read(old.get("payload").toString()), newJson = read(newer.get("payload").toString());
            var result = new LinkedHashMap<String,Object>();
            result.put("oldArchiveId", archiveId); result.put("newArchiveId", otherArchiveId); result.put("scopeId", scopeId);
            result.put("oldCreatedAt", old.get("created_at")); result.put("newCreatedAt", newer.get("created_at"));
            var scopeChanges = changes(oldJson.path("scope"), newJson.path("scope"), List.of("code","name","start","end","criteria","sourceReference","requestNote","version","decidedBy","decidedAt","decisionNote"));
            scopeChanges.addAll(changes(oldJson, newJson, List.of("note","scopeEvidenceSha256","savedScopeStatus","savedInputState")));
            result.put("scopeChanges", scopeChanges);
            result.put("profileChanges", profileChanges(oldJson.path("profiles"), newJson.path("profiles")));
            result.put("propertyChanges", propertyChanges(oldJson.path("comparisonRows"), newJson.path("comparisonRows")));
            boolean changed = !scopeChanges.isEmpty() || !((List<?>) result.get("profileChanges")).isEmpty() || !((List<?>) result.get("propertyChanges")).isEmpty();
            result.put("changed", changed);
            result.put("notes", List.of("差异只比较两份已保存文件，不重新生成当前依据，也不把历史留档改成当前有效。","显示名、原文和哈希以各自留档时保存内容为准；差异核对不开放单位成本或排名。"));
            return result;
        });
    }

    private void authorize(UUID propertyId, UUID scopeId) {
        var current = access.scope(propertyId); current.requireCatalogAdmin();
        var member = db.queryForObject("SELECT count(*) FROM comparison_scope_members WHERE tenant_id=? AND scope_id=? AND property_id=?", Integer.class, current.actor().tenantId(), scopeId, propertyId);
        if (member == null || member == 0) throw ApiException.missing();
        scopes.check(scopes.properties(scopeId), false);
    }

    private Map<String,Object> archive(UUID id) {
        var row = db.queryForList("SELECT a.* FROM comparison_archives a WHERE a.tenant_id=? AND a.id=?", access.actor().tenantId(), id).stream().findFirst().orElseThrow(ApiException::missing);
        return row;
    }

    private JsonNode read(String value) { try { return json.readTree(value); } catch (Exception e) { throw new IllegalStateException(e); } }

    private List<Map<String,Object>> changes(JsonNode old, JsonNode newer, List<String> fields) {
        var result = new ArrayList<Map<String,Object>>();
        for (String field : fields) if (!Objects.equals(old.get(field), newer.get(field))) {
            var row = new LinkedHashMap<String,Object>(); row.put("field", field); row.put("oldValue", value(old.get(field))); row.put("newValue", value(newer.get(field))); result.add(row);
        }
        return result;
    }

    private List<Map<String,Object>> profileChanges(JsonNode old, JsonNode newer) {
        Map<String,JsonNode> left = by(old, "property_id"), right = by(newer, "property_id");
        var result = new ArrayList<Map<String,Object>>(); var ids = new TreeSet<String>(); ids.addAll(left.keySet()); ids.addAll(right.keySet());
        for (String id : ids) {
            var fields = changes(left.getOrDefault(id, json.createObjectNode()), right.getOrDefault(id, json.createObjectNode()), List.of("room_type_mix","service_standard","operating_conditions","exclusions","evidence_reference"));
            if (!fields.isEmpty()) result.add(Map.of("propertyId", id, "changes", fields));
        }
        return result;
    }

    private List<Map<String,Object>> propertyChanges(JsonNode old, JsonNode newer) {
        Map<String,JsonNode> left = by(old, "propertyId"), right = by(newer, "propertyId");
        var result = new ArrayList<Map<String,Object>>(); var ids = new TreeSet<String>(); ids.addAll(left.keySet()); ids.addAll(right.keySet());
        for (String id : ids) {
            JsonNode a = left.getOrDefault(id, json.createObjectNode()), b = right.getOrDefault(id, json.createObjectNode());
            var fields = changes(a, b, List.of("propertyName","occupiedRoomNights","currentGroupReferenceAmount","unitCost","ranking"));
            if (!Objects.equals(a.path("consumptionReview").path("sourceSha256"), b.path("consumptionReview").path("sourceSha256"))) fields.add(Map.of("field","consumptionSourceSha256","oldValue",value(a.path("consumptionReview").path("sourceSha256")),"newValue",value(b.path("consumptionReview").path("sourceSha256"))));
            if (!Objects.equals(a.path("denominatorEvidence"), b.path("denominatorEvidence"))) fields.add(Map.of("field","denominatorEvidence","oldCount",a.path("denominatorEvidence").size(),"newCount",b.path("denominatorEvidence").size()));
            if (!Objects.equals(a.path("groupPriceEvidence"), b.path("groupPriceEvidence"))) fields.add(Map.of("field","groupPriceEvidence","oldCount",a.path("groupPriceEvidence").size(),"newCount",b.path("groupPriceEvidence").size()));
            if (!fields.isEmpty()) result.add(Map.of("propertyId", id, "propertyName", value(b.get("propertyName")), "changes", fields));
        }
        return result;
    }

    private Map<String,JsonNode> by(JsonNode array, String key) { var result = new TreeMap<String,JsonNode>(); if (array.isArray()) for (JsonNode node : array) if (node.has(key)) result.put(node.get(key).asText(), node); return result; }
    private Object value(JsonNode node) { return node == null || node.isMissingNode() || node.isNull() ? null : json.convertValue(node, Object.class); }
}
