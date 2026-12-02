BEGIN;

INSERT INTO history_l1.conversations(owner_id,id) VALUES
    ('cp1-owner','cp1-thread'), ('cp1-other','cp1-thread');
INSERT INTO history_l1.messages(owner_id,id,conversation_id,role,body) VALUES
    ('cp1-owner','cp1-message','cp1-thread','user','Synthetic retained message');

SET LOCAL ROLE history_app;
SELECT set_config('app.owner_id','cp1-owner',true);
DO $$
DECLARE changed integer;
BEGIN
    UPDATE history_l1.conversations SET state='deletion_requested'
     WHERE owner_id='cp1-other' AND id='cp1-thread' AND state='active';
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed <> 0 THEN RAISE EXCEPTION 'cross-owner update'; END IF;

    UPDATE history_l1.conversations SET state='deletion_requested'
     WHERE owner_id='cp1-owner' AND id='cp1-thread' AND state='active';
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed <> 1 THEN RAISE EXCEPTION 'own thread was not marked'; END IF;

    UPDATE history_l1.conversations SET state='deletion_requested'
     WHERE owner_id='cp1-owner' AND id='cp1-thread' AND state='active';
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed <> 0 THEN RAISE EXCEPTION 'repeat changed a deleted thread'; END IF;

    IF EXISTS (SELECT 1 FROM history_l1.conversations
               WHERE owner_id='cp1-owner' AND state='active')
       OR NOT EXISTS (SELECT 1 FROM history_l1.conversations
                       WHERE owner_id='cp1-owner' AND state='deletion_requested'
                         AND deleted_at IS NOT NULL)
       OR NOT EXISTS (SELECT 1 FROM history_l1.messages WHERE owner_id='cp1-owner' AND id='cp1-message') THEN
        RAISE EXCEPTION 'visibility or retention check failed';
    END IF;
    BEGIN
        UPDATE history_l1.conversations SET state='active'
         WHERE owner_id='cp1-owner' AND id='cp1-thread';
        RAISE EXCEPTION 'deleted thread resurfaced';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
END $$;

ROLLBACK;
