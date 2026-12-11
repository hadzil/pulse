CREATE SCHEMA IF NOT EXISTS pulse_support;

CREATE OR REPLACE VIEW pulse_support.accounts AS
SELECT id AS user_id, email, plan
FROM public.users;

CREATE OR REPLACE VIEW pulse_support.shared_lists AS
SELECT lists.owner_id AS user_id, lists.id AS list_id
FROM public.todo_lists AS lists
WHERE EXISTS (SELECT 1 FROM public.list_shares AS shares WHERE shares.list_id = lists.id);

CREATE OR REPLACE VIEW pulse_support.task_summaries AS
SELECT users.id AS user_id,
       count(DISTINCT lists.id) AS owned_lists,
       count(tasks.id) AS total_tasks,
       count(tasks.id) FILTER (WHERE tasks.completed) AS completed_tasks,
       count(tasks.id) FILTER (WHERE NOT tasks.completed) AS outstanding_tasks
FROM public.users AS users
LEFT JOIN public.todo_lists AS lists ON lists.owner_id = users.id
LEFT JOIN public.tasks AS tasks ON tasks.list_id = lists.id
GROUP BY users.id;
