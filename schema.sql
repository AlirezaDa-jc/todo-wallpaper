CREATE TABLE IF NOT EXISTS public.todos (
    id uuid PRIMARY KEY,
    position bigint GENERATED ALWAYS AS IDENTITY,
    body text NOT NULL CHECK (length(btrim(body)) > 0)
);

-- Run these grants after creating a dedicated login role named todo_wallpaper.
GRANT USAGE ON SCHEMA public TO todo_wallpaper;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.todos TO todo_wallpaper;
