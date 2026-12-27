BEGIN;
CREATE TABLE set_asides (                       -- the owner says this answer was not the client's
  item_id INTEGER PRIMARY KEY,
  workspace_id INTEGER NOT NULL,
  reason TEXT NOT NULL CHECK (trim(reason) <> ''),
  set_aside_at INTEGER NOT NULL,
  FOREIGN KEY (item_id, workspace_id) REFERENCES items(id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX set_asides_workspace ON set_asides(workspace_id);

-- What the app reads. A set-aside item is neither 'approved' nor 'declined' here.
CREATE VIEW items_now AS SELECT
  i.id, i.workspace_id, i.project_id, i.kind,
  CASE WHEN s.item_id IS NULL THEN i.status ELSE 'set_aside' END AS status,
  i.version, i.replaces_id, i.confirms_id, i.form_key, i.title, i.details, i.included, i.not_included,
  i.delivery_date, i.price_paise, i.no_charge, i.value_paise, i.extra_days, i.gst_mode, i.valid_until,
  i.agreed_on, i.note, i.link_nonce, i.link_hash, i.created_at, i.sent_at, i.expires_at, i.closed_at,
  i.decline_reason, i.nudged_at, i.link_dropped_at,
  CASE WHEN s.item_id IS NOT NULL THEN i.status END AS answer,      -- 'approved' or 'declined'
  s.set_aside_at, s.reason AS set_aside_reason
FROM items i LEFT JOIN set_asides s ON s.item_id = i.id;

CREATE TRIGGER set_asides_start BEFORE INSERT ON set_asides
WHEN NOT EXISTS (SELECT 1 FROM items WHERE id = NEW.item_id AND workspace_id = NEW.workspace_id
                 AND status IN ('approved','declined'))
  OR EXISTS (SELECT 1 FROM set_asides WHERE item_id = NEW.item_id)
  OR NOT EXISTS (SELECT 1 FROM dead_links WHERE link_hash = COALESCE(
    (SELECT link_hash FROM fresh_links WHERE item_id = NEW.item_id ORDER BY rowid DESC LIMIT 1),
    (SELECT link_hash FROM items WHERE id = NEW.item_id)))
BEGIN SELECT RAISE(ABORT, 'only an answer with a cut link can be set aside, once'); END;

CREATE TRIGGER set_asides_fixed BEFORE UPDATE ON set_asides
BEGIN SELECT RAISE(ABORT, 'set aside stays'); END;

CREATE TRIGGER set_asides_keep BEFORE DELETE ON set_asides
WHEN EXISTS (SELECT 1 FROM workspaces WHERE id = OLD.workspace_id)
BEGIN SELECT RAISE(ABORT, 'set aside stays'); END;

CREATE TRIGGER fresh_links_set_aside BEFORE INSERT ON fresh_links
WHEN EXISTS (SELECT 1 FROM set_asides WHERE item_id = NEW.item_id)
BEGIN SELECT RAISE(ABORT, 'answer was set aside'); END;

-- One live scope: an index cannot look at set_asides, so items_keep_id alone now holds this rule.
DROP INDEX one_scope;
DROP TRIGGER items_keep_id;
CREATE TRIGGER items_keep_id BEFORE UPDATE ON items
WHEN NEW.id <> OLD.id
  OR EXISTS (SELECT 1 FROM items WHERE workspace_id = NEW.workspace_id AND form_key = NEW.form_key
             AND id <> OLD.id)
  OR EXISTS (SELECT 1 FROM items WHERE link_hash = NEW.link_hash AND id <> OLD.id)
  OR EXISTS (SELECT 1 FROM items WHERE replaces_id = NEW.replaces_id AND id <> OLD.id)
  OR EXISTS (SELECT 1 FROM items WHERE confirms_id = NEW.confirms_id AND id <> OLD.id
             AND replaces_id IS NULL AND NEW.replaces_id IS NULL)
  OR (NEW.kind = 'scope' AND NEW.status IN ('sent','approved')
      AND NOT EXISTS (SELECT 1 FROM set_asides WHERE item_id = NEW.id)
      AND EXISTS (SELECT 1 FROM items o WHERE o.project_id = NEW.project_id AND o.id <> OLD.id
                  AND o.kind = 'scope' AND o.status IN ('sent','approved')
                  AND NOT EXISTS (SELECT 1 FROM set_asides WHERE item_id = o.id)))
BEGIN SELECT RAISE(ABORT, 'item cannot be replaced or renumbered'); END;
DROP TRIGGER projects_locked;
CREATE TRIGGER projects_locked BEFORE UPDATE OF
  agreed_paise, included, not_included, delivery_date, gst_mode ON projects
WHEN EXISTS (SELECT 1 FROM items i WHERE i.project_id = OLD.id AND i.status = 'approved'
             AND NOT EXISTS (SELECT 1 FROM set_asides WHERE item_id = i.id))
BEGIN SELECT RAISE(ABORT, 'project is locked'); END;
PRAGMA user_version = 2;
COMMIT;
