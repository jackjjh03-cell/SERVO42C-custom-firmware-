"""Shared colors and ttk styles for the Studio workspace."""
from tkinter import ttk


BACKGROUND = "#151e2b"
CHROME = "#101824"
SURFACE = "#202c3c"
PLOT = "#101925"
BORDER = "#34465d"
GRID = "#29384b"
TEXT = "#edf3fa"
MUTED = "#adbed2"
ACCENT = "#8bc7ff"
DISABLED_TEXT = "#8595a9"


def install(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    family = root.tk.call("font", "actual", "TkDefaultFont", "-family")
    root.configure(background=BACKGROUND)
    root.option_add("*TCombobox*Listbox.background", PLOT, "widgetDefault")
    root.option_add("*TCombobox*Listbox.foreground", TEXT, "widgetDefault")
    root.option_add("*TCombobox*Listbox.selectBackground", "#284d73", "widgetDefault")
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT, "widgetDefault")

    style.configure(".", background=BACKGROUND, foreground=TEXT,
                    bordercolor=BORDER, lightcolor=BACKGROUND, darkcolor=BACKGROUND,
                    focuscolor=ACCENT)
    style.configure("TLabel", foreground=TEXT)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Heading.TLabel", font=(family, 15, "bold"))
    style.configure("Chrome.TFrame", background=CHROME)
    style.configure("Chrome.TLabel", background=CHROME, foreground=MUTED)
    style.configure("Brand.Chrome.TLabel", foreground=TEXT, font=(family, 17, "bold"))
    style.configure("Connection.Chrome.TLabel", padding=(9, 4), background=SURFACE,
                    font=(family, 9, "bold"))
    style.configure("Online.Connection.Chrome.TLabel", background="#18362f", foreground="#a3e5c4")
    style.configure("Attention.Connection.Chrome.TLabel", background="#3d3021", foreground="#f6cf91")
    style.configure("Workspace.Chrome.TLabel", padding=(8, 7), font=(family, 9, "bold"))
    style.configure("Status.Chrome.TLabel", padding=(8, 7), foreground=TEXT)

    style.configure("TButton", padding=(10, 6), borderwidth=1, relief="flat")
    for name, normal, hover, pressed, foreground in (
        ("TButton", "#2a3a4e", "#364d66", "#233248", TEXT),
        ("Primary.TButton", "#2467a5", "#307cbd", "#205588", "#ffffff"),
        ("Enable.TButton", "#21634b", "#2c795c", "#1b513d", "#ffffff"),
        ("Stop.TButton", "#a93e48", "#bf4b55", "#86323b", "#ffffff"),
        ("Brake.TButton", "#705121", "#83602a", "#58401b", "#fff0da"),
    ):
        style.configure(name, background=normal, foreground=foreground,
                        bordercolor=normal, lightcolor=normal, darkcolor=normal)
        style.map(name, background=[("disabled", "#212c39"), ("pressed", pressed), ("active", hover)],
                  foreground=[("disabled", DISABLED_TEXT)],
                  bordercolor=[("disabled", "#212c39"), ("focus", ACCENT)])

    style.configure("Nav.TButton", background=CHROME, foreground=MUTED,
                    padding=(11, 7), anchor="w", bordercolor=CHROME,
                    lightcolor=CHROME, darkcolor=CHROME)
    style.map("Nav.TButton",
              background=[("disabled", CHROME), ("selected", "#233e59"), ("active", SURFACE)],
              foreground=[("disabled", DISABLED_TEXT), ("selected", TEXT), ("active", TEXT)],
              bordercolor=[("focus", ACCENT), ("selected", "#406687")])

    for name in ("TEntry", "TCombobox"):
        style.configure(name, fieldbackground=PLOT, foreground=TEXT, padding=5,
                        insertcolor=TEXT, selectbackground="#284d73", selectforeground=TEXT,
                        bordercolor=BORDER, lightcolor=PLOT, darkcolor=PLOT)
        style.map(name, fieldbackground=[("disabled", SURFACE), ("readonly", PLOT)],
                  foreground=[("disabled", DISABLED_TEXT), ("readonly", TEXT)],
                  bordercolor=[("focus", ACCENT)])
    style.configure("TCombobox", background=SURFACE, arrowcolor=MUTED, arrowsize=12)
    style.map("TCombobox", arrowcolor=[("disabled", DISABLED_TEXT), ("active", TEXT)])

    for name in ("TRadiobutton", "TCheckbutton"):
        style.configure(name, indicatorbackground=PLOT, indicatorforeground=TEXT)
        style.map(name, background=[("active", SURFACE)],
                  foreground=[("disabled", DISABLED_TEXT)],
                  indicatorbackground=[("selected", "#2467a5"), ("disabled", SURFACE)])
    style.configure("TLabelframe", relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", font=(family, 10, "bold"))
    style.configure("TSeparator", background=BORDER)
    style.configure("TNotebook", padding=0, borderwidth=1)
    style.configure("Workspace.TNotebook", borderwidth=0)
    style.layout("Workspace.TNotebook.Tab", [])
    style.configure("TNotebook.Tab", padding=(10, 6), background=SURFACE, foreground=MUTED,
                    bordercolor=BORDER, lightcolor=SURFACE, darkcolor=SURFACE)
    style.map("TNotebook.Tab",
              background=[("selected", "#243e59"), ("active", "#2b394d")],
              foreground=[("disabled", DISABLED_TEXT), ("selected", TEXT)],
              lightcolor=[("selected", "#496a8b"), ("!selected", BORDER)],
              bordercolor=[("selected", "#496a8b"), ("!selected", BORDER)])
    style.configure("TScrollbar", background=SURFACE, troughcolor=CHROME,
                    arrowcolor=MUTED, bordercolor=CHROME, arrowsize=12)
    style.map("TScrollbar", background=[("pressed", "#4a617a"), ("active", "#394e66")])
    style.configure("Treeview", background=PLOT, fieldbackground=PLOT, rowheight=24)
    style.configure("Treeview.Heading", background=SURFACE, padding=(8, 6), font=(family, 10, "bold"))
    style.map("Treeview", background=[("selected", "#284d73")], foreground=[("selected", TEXT)])
    style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=PLOT,
                    lightcolor=ACCENT, darkcolor=ACCENT)

    style.configure("Metric.TFrame", background=SURFACE, borderwidth=1, relief="solid")
    style.configure("Surface.TFrame", background=SURFACE)
    style.configure("MetricLabel.TLabel", background=SURFACE, foreground=MUTED)
    style.configure("MetricValue.TLabel", background=SURFACE, font=(family, 18, "bold"))
    style.configure("Position.MetricValue.TLabel", foreground=ACCENT)
    style.configure("Readiness.Heading.TLabel", background=SURFACE)
    style.configure("Hint.TFrame", background="#1a2b40")
    style.configure("Hint.TLabel", background="#1a2b40", foreground="#b8d6f4")


def wrap_control_groups(container, primary, secondary):
    """Fit two intact control groups across the row or stack them."""
    primary.grid(row=0, column=0, sticky="w")

    def reflow(_event):
        if not secondary.winfo_manager():
            return
        side_by_side = container.winfo_width() >= primary.winfo_reqwidth() + secondary.winfo_reqwidth() + 8
        row, column = (0, 1) if side_by_side else (1, 0)
        current = secondary.grid_info()
        if (current["row"], current["column"]) != (row, column):
            secondary.grid_configure(row=row, column=column,
                                     padx=(8, 0) if side_by_side else 0,
                                     pady=0 if side_by_side else (3, 0))

    for frame in (container, primary, secondary):
        frame.bind("<Configure>", reflow)
