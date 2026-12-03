CREATE TABLE item_units (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,item_id uuid NOT NULL,
 name varchar(20) NOT NULL,factor numeric(18,6) NOT NULL CHECK(factor>0),
 approved_by uuid NOT NULL,approved_at timestamptz NOT NULL DEFAULT now(),approval_note text NOT NULL,
 UNIQUE(item_id,name),UNIQUE(tenant_id,property_id,item_id,id),
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id)
);
ALTER TABLE stock_movements DROP CONSTRAINT stock_movements_kind_check;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movements_check;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id));
CREATE UNIQUE INDEX stock_movements_scope ON stock_movements(tenant_id,property_id,id);
ALTER TABLE stock_movements ADD COLUMN entered_quantity numeric(18,3);
ALTER TABLE stock_movements ADD COLUMN entered_unit varchar(20);
ALTER TABLE stock_movements ADD COLUMN conversion_factor numeric(18,6);
ALTER TABLE stock_movements ADD COLUMN source_movement_id uuid;
ALTER TABLE stock_movements ADD FOREIGN KEY(tenant_id,property_id,source_movement_id) REFERENCES stock_movements(tenant_id,property_id,id);
ALTER TABLE stock_movements ADD CONSTRAINT stock_return_source CHECK((kind='RETURN')=(source_movement_id IS NOT NULL));
ALTER TABLE stock_movements ADD CONSTRAINT stock_entered_snapshot CHECK(
 (entered_quantity IS NULL AND entered_unit IS NULL AND conversion_factor IS NULL) OR
 (entered_quantity>0 AND entered_unit IS NOT NULL AND conversion_factor>0 AND quantity=entered_quantity*conversion_factor));
CREATE TABLE stock_counts (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,item_id uuid NOT NULL,location_id uuid NOT NULL,
 book_quantity numeric(18,3) NOT NULL,book_version integer NOT NULL,counted_quantity numeric(18,3),
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','REVIEW','APPROVED','CANCELLED')),
 version integer NOT NULL DEFAULT 0,counter_id uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 counted_at timestamptz,count_note text,approved_by uuid,approved_at timestamptz,approval_note text,movement_id uuid,
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,counter_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 CHECK(book_quantity>=0 AND (counted_quantity IS NULL OR counted_quantity>=0)),
 CHECK(status NOT IN ('REVIEW','APPROVED') OR counted_quantity IS NOT NULL)
);
CREATE UNIQUE INDEX stock_count_open ON stock_counts(item_id,location_id) WHERE status IN ('DRAFT','REVIEW');
