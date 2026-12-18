BEGIN;

ALTER TABLE coach_l1.coach_turn_receipts
    ADD COLUMN conversation_id text,
    ADD COLUMN message_id text,
    ADD CONSTRAINT coach_turn_history_pair CHECK ((conversation_id IS NULL) = (message_id IS NULL)),
    ADD CONSTRAINT coach_turn_history_message FOREIGN KEY (owner_id, conversation_id, message_id)
        REFERENCES history_l1.messages(owner_id, conversation_id, id),
    ADD CONSTRAINT coach_turn_history_unique UNIQUE (owner_id, message_id);

COMMIT;
