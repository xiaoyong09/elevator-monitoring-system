ALTER TABLE material_correction_cases ADD CONSTRAINT material_shadow_mode_explicit
 CHECK(COALESCE(source_content::jsonb->>'postingMode'='SHADOW_ONLY',false));
