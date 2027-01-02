-- 0010_chat_note: a chat with a talk in it, copied into a meeting of mode `solo` so that it can have a
-- note (one each). The note stays when its chat is deleted. A copied line keeps the message it came
-- from and when that was said; its id is made from the message's, so copying again keeps it.
-- Source: docs/superpowers/specs/2026-12-29-talk-design.md §8; keep BUILD.md §8.2 in sync.
ALTER TABLE meeting ADD COLUMN conversation_id TEXT REFERENCES conversation(id) ON DELETE SET NULL;
CREATE UNIQUE INDEX meeting_conversation ON meeting(conversation_id) WHERE conversation_id IS NOT NULL;
ALTER TABLE utterance ADD COLUMN message_id TEXT;     -- NULL for what was recorded
ALTER TABLE utterance ADD COLUMN said_at INTEGER;     -- epoch ms, with message_id
CREATE INDEX utterance_message ON utterance(message_id) WHERE message_id IS NOT NULL;

-- A next step of such a note that is a chat's task: the task has its status, due date and reminder.
ALTER TABLE action_item ADD COLUMN task_id TEXT REFERENCES task(id) ON DELETE SET NULL;
CREATE INDEX action_item_task ON action_item(task_id) WHERE task_id IS NOT NULL;

-- task.status has one more value, undone: taken back in its chat, and remembered so that the note
-- does not bring it back. Its words go with the chat.
CREATE TRIGGER undone_tasks_emptied BEFORE DELETE ON conversation BEGIN
  UPDATE task SET text = '', who = NULL, for_whom = NULL, person_id = NULL, due = NULL, before_json = NULL
    WHERE conversation_id = OLD.id AND status = 'undone';
END;

-- An answer emptied because a meeting it used was deleted is emptied in the copy too, and the note's
-- points that rest on it go.
CREATE TRIGGER copied_answer_removed AFTER UPDATE OF state ON message
  WHEN NEW.state = 'removed' AND OLD.state != 'removed' BEGIN
  DELETE FROM output_block WHERE EXISTS (SELECT 1 FROM json_each(output_block.citations_json) c
    JOIN utterance u ON u.id = c.value WHERE u.message_id = NEW.id);
  DELETE FROM action_item WHERE EXISTS (SELECT 1 FROM json_each(action_item.citations_json) c
    JOIN utterance u ON u.id = c.value WHERE u.message_id = NEW.id);
  DELETE FROM decision WHERE EXISTS (SELECT 1 FROM json_each(decision.citations_json) c
    JOIN utterance u ON u.id = c.value WHERE u.message_id = NEW.id);
  DELETE FROM open_question WHERE EXISTS (SELECT 1 FROM json_each(open_question.citations_json) c
    JOIN utterance u ON u.id = c.value WHERE u.message_id = NEW.id);
  UPDATE utterance SET text = '' WHERE message_id = NEW.id;
END;
