"""The studio (/studio): every book on one shelf, and one book at a time in four modes -
create, run, pages, versions - with the room's machinery out of sight.

    create    one chat box; anything in it can be saved as material (input/), research
              (references/) or a character's art lock (style/locks/<name>-sunburst/, drawn by
              Sunburst from the words, or a dropped image as it is)
    run       one button with a budget: intake (taking the suggested answers), production, a
              preview page as early as the book allows, then every page drawn in order. A bar,
              an ETA, the dollars spent, and a stop that keeps whatever is finished
    pages     the book as pages: drawn where drawn, the script set as a page where not
    versions  a named copy of the book's words and pages, to compare and to bring back

It calls what the room already does - room rounds, open items, magic, render.page - and keeps
its own state under data/worlds/<slug>/studio/:

    chat.json            the conversation
    run.json             the last run: budget, steps, spent, status
    versions/<id>/       saved versions (meta.json beside a copy of the files)

The parts are in this package, one module per section; every name is re-exported here, so
callers keep using studio.<name>."""
from .core import (  # noqa: F401
    COST_PAGE,
    DRAW_WORKERS,
    IMAGE_SUFFIXES,
    KINDS,
    MAX_INTAKE_ROUNDS,
    PREVIEW_PAGE,
    TAG,
    _dir,
    _load,
    _lock,
    _save,
)
from .shelf import (  # noqa: F401
    _art,
    _shown,
    books,
    mode,
    running,
    title,
)
from .create import (  # noqa: F401
    CHAT_SYSTEM,
    _context,
    _free_name,
    _path,
    chat_history,
    clear_chat,
    files,
    read_file,
    remove_file,
    save_image,
    save_text,
    say,
)
from .locking import (  # noqa: F401
    LOCKS_DIR,
    _lock_dir,
    _lock_jobs,
    discard_lock,
    keep_lock,
    locks,
    redraw_lock,
    save_lock,
)
from .bookrun import (  # noqa: F401
    STEPS,
    Stopped,
    TITLES,
    _audition,
    _check,
    _draw,
    _draw_pages,
    _estimates,
    _intake,
    _layouts_time,
    _log,
    _magic_to_final,
    _magic_to_page1,
    _mark_through,
    _noop,
    _preview,
    _run,
    _set,
    _spent_since,
    _step,
    _wait_magic,
    _wait_round,
    _watch,
    run_state,
    start_run,
    stop_run,
    where,
)
from .paging import (  # noqa: F401
    pages,
    set_pages,
    state,
)
from .versioning import (  # noqa: F401
    SNAP_DIRS,
    SNAP_FILES,
    _copier,
    _page_line,
    _version_dir,
    book_major,
    chapters,
    composite,
    composite_pdf,
    pages_zip,
    restore_version,
    save_version,
    version_page,
    versions,
)
from .onepage import (  # noqa: F401
    FINAL_WORKERS,
    LETTER_PROMPT,
    PAGE_SYSTEM,
    SUNBURST_OFF,
    _BROKE,
    _BUSY,
    _apply_words,
    _check_free,
    _final,
    _fix_jobs,
    _geometry,
    _items_text,
    _letter_lines,
    _letter_with_model,
    _page_file,
    _page_image,
    _proof_refresh,
    _script_of,
    _sfx_drawn,
    final_letter,
    final_state,
    fix_from_layout,
    fix_page,
    page_chat,
    page_say,
    page_state,
    page_words,
    reletter,
    save_words,
)
from .drawing import (  # noqa: F401
    DRAW_SECONDS,
    LAYOUT_ASK,
    LAYOUT_WORKERS,
    _add_layout,
    _ask_layout,
    _lay_out,
    _layout_block,
    _layout_jobs,
    _layout_rules,
    _norm,
    chapter_pages,
    draw_page,
    lay_out_page,
    lay_out_pages,
    layout_jobs,
)
