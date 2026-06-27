import os
import shutil
import threading
import queue
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

CONFIG_FILE = "disk_analyzer_config.json"

MATPLOTLIB_ERROR = ""
# Safely attempt to load Matplotlib
try:
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    import matplotlib.patches as patches
    MATPLOTLIB_AVAILABLE = True
except Exception as e:
    MATPLOTLIB_AVAILABLE = False
    MATPLOTLIB_ERROR = str(e)

# Safely attempt to load safe deletion library
try:
    from send2trash import send2trash
    SEND2TRASH_AVAILABLE = True
except ImportError:
    SEND2TRASH_AVAILABLE = False

def format_size(size_in_bytes):
    """Converts bytes to a human-readable format."""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_in_bytes < 1024.0:
            return f"{size_in_bytes:.2f} {unit}"
        size_in_bytes /= 1024.0
    return f"{size_in_bytes:.2f} PB"

class TreeNode:
    """Data structure holding file info. Thread-safe for async size bubbling."""
    def __init__(self, path, is_dir, parent=None):
        self.path = path
        self.name = os.path.basename(path) or path  # Fallback for root drives like 'C:\'
        self.is_dir = is_dir
        self.parent = parent
        self._size = 0
        self.children = []
        self.access_denied = False
        self.lock = threading.Lock() # Protects async modifications from the UI thread

    @property
    def size(self):
        return self._size

    def add_size(self, amount):
        """Recursively bubbles up the file size to parent directories in real-time."""
        with self.lock:
            self._size += amount
        if self.parent:
            self.parent.add_size(amount)


class DiskAnalyzerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Advanced Disk Analyzer (Lazy Loading & Visualization)")
        self.root.geometry("1200x750")

        self.scan_thread = None
        self.cancel_scan = False
        self.is_scanning = False
        self.queue = queue.Queue()
        self.files_scanned = 0

        self.tree_nodes_map = {}
        self.details_nodes_map = {}
        self.root_node = None
        self.current_selected_node = None

        # Setup preferences state
        self.show_tree_var = tk.BooleanVar(value=False)
        self.dark_mode = False
        self.load_config()

        # Delete Queue state
        self.queued_nodes = set()
        self.queue_nodes_map = {}
        self.target_for_queue = None

        self._setup_ui()
        self.apply_theme()
        self.toggle_tree_view() # Applies the loaded initial state

        self._check_queue()
        self._periodic_ui_update()

    def load_config(self):
        """Loads user preferences from a JSON file."""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r') as f:
                    config = json.load(f)
                    self.dark_mode = config.get("dark_mode", False)
                    self.show_tree_var.set(config.get("show_tree", False))
            except Exception:
                pass

    def save_config(self):
        """Saves user preferences to a JSON file."""
        try:
            with open(CONFIG_FILE, 'w') as f:
                json.dump({
                    "dark_mode": self.dark_mode,
                    "show_tree": self.show_tree_var.get()
                }, f)
        except Exception:
            pass

    def _setup_ui(self):
        # Menu Bar
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Close", command=self.root.destroy)

        config_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Config", menu=config_menu)
        config_menu.add_checkbutton(label="Show Global Tree View", variable=self.show_tree_var, command=self.toggle_tree_view)
        config_menu.add_command(label="Toggle Dark Mode", command=self.toggle_theme)

        # Top Toolbar
        toolbar = ttk.Frame(self.root, padding="5")
        toolbar.pack(side=tk.TOP, fill=tk.X)

        self.btn_scan = ttk.Button(toolbar, text="Select & Scan Directory", command=self.start_scan)
        self.btn_scan.pack(side=tk.LEFT, padx=5)

        self.btn_queue = ttk.Button(toolbar, text="Queue Selected", command=self.add_to_queue, state=tk.DISABLED)
        self.btn_queue.pack(side=tk.LEFT, padx=5)

        # Status Bar
        self.status_var = tk.StringVar()
        self.status_var.set("Ready. Select a directory to begin.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, anchor=tk.W, padding="2")
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        # Main Paned Window (Splitters)
        self.paned_window = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        self.paned_window.pack(fill=tk.BOTH, expand=True)

        # PANE 1: Global Treeview (Hidden by default based on show_tree_var)
        self.tree_frame = ttk.Frame(self.paned_window)

        columns = ("size", "type", "path")
        self.tree = ttk.Treeview(self.tree_frame, columns=columns)
        self.tree.heading("#0", text="Name", anchor=tk.W)
        self.tree.heading("size", text="Size", anchor=tk.E)
        self.tree.heading("type", text="Type", anchor=tk.W)
        self.tree.heading("path", text="Full Path", anchor=tk.W)

        self.tree.column("#0", width=250, minwidth=150)
        self.tree.column("size", width=80, minwidth=60, anchor=tk.E)
        self.tree.column("type", width=70, minwidth=50)
        self.tree.column("path", width=250, minwidth=150)

        scrollbar = ttk.Scrollbar(self.tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.tree.bind("<<TreeviewOpen>>", self.on_tree_expand)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)

        # PANE 2: Chart
        self.chart_frame = ttk.Frame(self.paned_window)
        self.paned_window.add(self.chart_frame, weight=3)

        if MATPLOTLIB_AVAILABLE:
            self.fig = Figure(figsize=(5, 5), dpi=100)
            self.fig.subplots_adjust(left=0.05, right=0.95, top=0.95, bottom=0.05)
            self.ax = self.fig.add_subplot(111)
            self.ax.axis('off') # Hide default coordinate axes
            self.canvas = FigureCanvasTkAgg(self.fig, master=self.chart_frame)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            self.canvas.mpl_connect('pick_event', self.on_chart_pick)
        else:
            msg = f"Chart disabled due to import error:\n{MATPLOTLIB_ERROR}\n\nMake sure matplotlib is installed in this Python environment:\npython -m pip install matplotlib"
            lbl = ttk.Label(self.chart_frame, text=msg, justify=tk.CENTER)
            lbl.pack(expand=True)

        # PANE 3: Right Side (Split vertically into Details and Delete Queue)
        self.right_paned_window = ttk.PanedWindow(self.paned_window, orient=tk.VERTICAL)
        self.paned_window.add(self.right_paned_window, weight=2)

        # 3A: Details List
        self.details_frame = ttk.Frame(self.right_paned_window)
        self.right_paned_window.add(self.details_frame, weight=3)

        self.details_title = ttk.Label(self.details_frame, text="No Selection", font=("TkDefaultFont", 11, "bold"), anchor=tk.CENTER)
        self.details_title.pack(side=tk.TOP, fill=tk.X, pady=8)

        self.details_tree = ttk.Treeview(self.details_frame, columns=("name", "size"), show="headings")
        self.details_tree.heading("name", text="Item Name", anchor=tk.W)
        self.details_tree.heading("size", text="Size", anchor=tk.E)

        self.details_tree.column("name", width=180, minwidth=100)
        self.details_tree.column("size", width=80, minwidth=60, anchor=tk.E)

        details_scrollbar = ttk.Scrollbar(self.details_frame, orient=tk.VERTICAL, command=self.details_tree.yview)
        self.details_tree.configure(yscrollcommand=details_scrollbar.set)
        details_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.details_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.details_tree.bind("<Double-1>", self.on_details_double_click)
        self.details_tree.bind("<<TreeviewSelect>>", self.on_details_select)

        # 3B: Delete Queue
        self.queue_frame = ttk.Frame(self.right_paned_window)
        self.right_paned_window.add(self.queue_frame, weight=2)

        self.queue_title = ttk.Label(self.queue_frame, text="Delete Queue (0 items)", font=("TkDefaultFont", 10, "bold"), anchor=tk.W)
        self.queue_title.pack(side=tk.TOP, fill=tk.X, pady=(15, 5), padx=5)

        self.queue_tree = ttk.Treeview(self.queue_frame, columns=("name", "path", "size"), show="headings")
        self.queue_tree.heading("name", text="Queued Item")
        self.queue_tree.heading("path", text="Path")
        self.queue_tree.heading("size", text="Size")

        self.queue_tree.column("name", width=120)
        self.queue_tree.column("path", width=150)
        self.queue_tree.column("size", width=60, anchor=tk.E)

        q_scrollbar = ttk.Scrollbar(self.queue_frame, orient=tk.VERTICAL, command=self.queue_tree.yview)
        self.queue_tree.configure(yscrollcommand=q_scrollbar.set)
        q_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.queue_tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        q_btn_frame = ttk.Frame(self.queue_frame)
        q_btn_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=5)

        self.btn_remove_queue = ttk.Button(q_btn_frame, text="Remove from Queue", command=self.remove_from_queue)
        self.btn_remove_queue.pack(side=tk.LEFT, padx=2)

        self.btn_delete_all = ttk.Button(q_btn_frame, text="Delete Permanently", command=lambda: self.execute_queue(permanent=True), state=tk.DISABLED)
        self.btn_delete_all.pack(side=tk.RIGHT, padx=2)

        self.btn_trash_all = ttk.Button(q_btn_frame, text="Trash All", command=lambda: self.execute_queue(permanent=False), state=tk.DISABLED)
        self.btn_trash_all.pack(side=tk.RIGHT, padx=2)


    def apply_theme(self):
        """Applies colors to Tkinter and Matplotlib based on the current mode."""
        style = ttk.Style()
        try:
            style.theme_use('clam') # 'clam' allows clean background overrides
        except tk.TclError:
            pass

        bg = "#2b2b2b" if self.dark_mode else "#ffffff"
        fg = "#ffffff" if self.dark_mode else "#000000"
        alt_bg = "#3c3f41" if self.dark_mode else "#f0f0f0"
        highlight = "#4a90e2"

        style.configure(".", background=alt_bg, foreground=fg)
        style.configure("Treeview", background=bg, fieldbackground=bg, foreground=fg)
        style.configure("Treeview.Heading", background=alt_bg, foreground=fg)
        style.map("Treeview", background=[('selected', highlight)], foreground=[('selected', '#ffffff')])

        self.root.configure(bg=alt_bg)
        if MATPLOTLIB_AVAILABLE:
            self.update_chart()

    def toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.apply_theme()
        self.save_config()

    def toggle_tree_view(self):
        """Shows or hides the left-hand global tree view pane."""
        if self.show_tree_var.get():
            try:
                self.paned_window.insert(0, self.tree_frame, weight=3)
            except tk.TclError:
                pass
        else:
            try:
                self.paned_window.forget(self.tree_frame)
            except tk.TclError:
                pass
        self.save_config()

    def _extract_wedges(self, pie_result):
        """
        Robust helper to recursively flatten whatever nested tuple/list structure
        Matplotlib's pie() returns across different versions, plucking out only the Wedge shapes.
        """
        wedges = []
        def flatten(item):
            if isinstance(item, (list, tuple)):
                for sub in item:
                    flatten(sub)
            elif isinstance(item, patches.Wedge):
                wedges.append(item)

        flatten(pie_result)
        return wedges

    def update_chart(self):
        """Draws an interactive donut pie chart and populates the details panel."""
        # Clear Details Panel
        self.details_tree.delete(*self.details_tree.get_children())
        self.details_nodes_map.clear()

        if not MATPLOTLIB_AVAILABLE:
            return

        self.ax.clear()
        self.ax.axis('off')

        bg_color = "#2b2b2b" if self.dark_mode else "#ffffff"
        fg_color = "#ffffff" if self.dark_mode else "#000000"
        alt_bg = "#3c3f41" if self.dark_mode else "#f0f0f0"
        file_color = "#4a90e2" # A nice distinctive blue for single files

        self.fig.patch.set_facecolor(bg_color)
        self.ax.set_facecolor(bg_color)

        self.wedge_to_node = {} # Reset click mappings
        self.center_circle = None
        self.center_circle_node = None

        node = self.current_selected_node
        if not node or node.size == 0:
            self.details_title.config(text="No Selection")
            if not self.is_scanning:
                self.ax.text(0.5, 0.5, "Scan a directory to\nsee visualization",
                             ha='center', va='center', color=fg_color,
                             transform=self.ax.transAxes, fontsize=12)
            self.canvas.draw()
            return

        self.details_title.config(text=f"Contents of: {node.name}")

        # Dedicated File View
        if not node.is_dir:
            # Render file as a solid full circle pie chart with 1 slice
            pie_result = self.ax.pie([1], colors=[file_color], radius=0.6)
            wedges = self._extract_wedges(pie_result)

            if wedges and hasattr(wedges[0], 'set_picker'):
                wedges[0].set_picker(True)
                self.wedge_to_node[wedges[0]] = node.parent # Clicking the file bubble goes back up

            self.ax.text(0, 0.15, "📄 File", ha='center', va='center', color="#ffffff", fontsize=10)
            self.ax.text(0, -0.15, format_size(node.size), ha='center', va='center', color="#ffffff", fontsize=10)
            self.ax.text(0, -0.4, "⮤ Click to Go Up", ha='center', va='center', color=fg_color, fontsize=10)

            # Populate details with just the file
            item_id = self.details_tree.insert("", "end", values=(f"📄 {node.name}", format_size(node.size)))
            self.details_nodes_map[item_id] = node

            self.canvas.draw()
            return

        with node.lock:
            children = list(node.children)

        # Sort so largest items are first
        children.sort(key=lambda x: x.size, reverse=True)

        # Populate the Right-Side Details Table
        for c in children:
            icon = "📁 " if c.is_dir else "📄 "
            item_id = self.details_tree.insert("", "end", values=(icon + c.name, format_size(c.size)))
            self.details_nodes_map[item_id] = c

        # Group small files into 'Other' for the chart visualization
        threshold = node.size * 0.02 # 2% threshold
        sizes = []
        plotted_nodes = []
        other_size = 0

        for c in children:
            if c.size > threshold:
                sizes.append(c.size)
                plotted_nodes.append(c)
            else:
                other_size += c.size

        if other_size > 0:
            sizes.append(other_size)
            plotted_nodes.append(None) # None = Not clickable

        if sizes:
            # Wedgeprops width creates the Donut/Sunburst effect.
            pie_result = self.ax.pie(sizes, startangle=90, wedgeprops=dict(width=0.6, edgecolor=bg_color))
            wedges = self._extract_wedges(pie_result)

            # Map wedges to their tree nodes so we can click them
            if wedges:
                for wedge, child_node in zip(wedges, plotted_nodes):
                    if child_node and hasattr(wedge, 'set_picker'):
                        wedge.set_picker(True)
                        self.wedge_to_node[wedge] = child_node

            # Interactive Center Circle (The "Hole" of the donut)
            if node.parent:
                self.center_circle = patches.Circle((0,0), 0.4, color=alt_bg, picker=True)
                self.ax.add_patch(self.center_circle)
                self.center_circle_node = node.parent
                self.ax.text(0, 0, "⮤ Go Up", ha='center', va='center', color=fg_color, fontweight='bold', fontsize=10)
            else:
                # If we are at the root, just display the total size
                self.center_circle = patches.Circle((0,0), 0.4, color=bg_color)
                self.ax.add_patch(self.center_circle)
                self.ax.text(0, 0, format_size(node.size), ha='center', va='center', color=fg_color, fontweight='bold', fontsize=10)

        self.canvas.draw()

    def on_chart_pick(self, event):
        """Triggered when a user clicks a slice or the center of the pie chart."""
        artist = event.artist
        target_node = None

        if artist in self.wedge_to_node:
            target_node = self.wedge_to_node[artist]
        elif hasattr(self, 'center_circle') and artist == self.center_circle:
            target_node = self.center_circle_node

        if target_node:
            self.navigate_to_node(target_node)

    def on_details_double_click(self, event):
        """Triggered when double clicking an item in the right-side details panel."""
        item_id = self.details_tree.focus()
        if not item_id:
            return

        target_node = self.details_nodes_map.get(item_id)
        if target_node:
            self.navigate_to_node(target_node)

    def on_details_select(self, event):
        """Triggered when clicking to highlight an item in the details panel."""
        selected = self.details_tree.selection()
        if selected:
            self.btn_queue.config(state=tk.NORMAL)
            self.target_for_queue = self.details_nodes_map.get(selected[0])

    def navigate_to_node(self, target_node):
        """Programmatically selects a node in the treeview (expanding parents if necessary)."""
        # Ensure parent is expanded so the child is visible in the tree
        if target_node.parent:
            parent_id = self._get_item_id_for_node(target_node.parent)
            if parent_id:
                self.tree.item(parent_id, open=True)
                self._populate_open_folders("") # Force generation of children in UI

        item_id = self._get_item_id_for_node(target_node)
        if item_id:
            self.tree.selection_set(item_id)
            self.tree.focus(item_id)
            self.tree.see(item_id)

            # If the tree view is hidden, the selection event doesn't trigger visually for the user to chart it
            # so we manually trigger the update chart in case they navigated via pie-chart or details-list
            self.current_selected_node = self.tree_nodes_map.get(item_id)
            self.update_chart()

    def _get_item_id_for_node(self, target_node):
        """Helper to reverse lookup a Tkinter Treeview Item ID from a TreeNode."""
        for item_id, node in self.tree_nodes_map.items():
            if node == target_node:
                return item_id
        return None

    # --- DELETE QUEUE LOGIC ---
    def add_to_queue(self):
        if not self.target_for_queue: return
        node = self.target_for_queue
        if node not in self.queued_nodes:
            self.queued_nodes.add(node)
            self.update_queue_ui()

    def remove_from_queue(self):
        selected = self.queue_tree.selection()
        for item_id in selected:
            node = self.queue_nodes_map.get(item_id)
            if node in self.queued_nodes:
                self.queued_nodes.remove(node)
        self.update_queue_ui()

    def update_queue_ui(self):
        """Refreshes the delete queue list and toggle button states."""
        self.queue_tree.delete(*self.queue_tree.get_children())
        self.queue_nodes_map.clear()

        for node in self.queued_nodes:
            item_id = self.queue_tree.insert("", "end", values=(node.name, node.path, format_size(node.size)))
            self.queue_nodes_map[item_id] = node

        self.queue_title.config(text=f"Delete Queue ({len(self.queued_nodes)} items)")

        state = tk.NORMAL if self.queued_nodes else tk.DISABLED
        self.btn_delete_all.config(state=state)

        if SEND2TRASH_AVAILABLE:
            self.btn_trash_all.config(state=state)
        else:
            self.btn_trash_all.config(state=tk.DISABLED)

    def execute_queue(self, permanent=False):
        """Processes all items in the queue, handling safe deletion and dynamic UI updates."""
        if not self.queued_nodes: return

        if permanent:
            msg = f"Permanently delete {len(self.queued_nodes)} items?\n\nWARNING: This bypasses the recycle bin and cannot be undone!"
        else:
            msg = f"Move {len(self.queued_nodes)} items to the Trash/Recycle Bin?"

        if not messagebox.askyesno("Confirm", msg, icon='warning'):
            return

        # Sort by path length to safely delete parent directories before their children
        nodes_to_delete = sorted(list(self.queued_nodes), key=lambda x: len(x.path))

        for node in nodes_to_delete:
            if not os.path.exists(node.path):
                # Path already gone (e.g. parent directory was just deleted in a previous loop iteration)
                if node in self.queued_nodes:
                    self.queued_nodes.remove(node)
                continue

            try:
                if permanent:
                    if node.is_dir: shutil.rmtree(node.path)
                    else: os.remove(node.path)
                else:
                    send2trash(node.path)

                # Dynamically subtract this file's size from the memory tree all the way to root
                if node.parent:
                    node.parent.add_size(-node.size)
                    with node.parent.lock:
                        if node in node.parent.children:
                            node.parent.children.remove(node)

                # Remove from UI global tree if it is currently visible
                item_id = self._get_item_id_for_node(node)
                if item_id and self.tree.exists(item_id):
                    self.tree.delete(item_id)

                self.queued_nodes.remove(node)
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete {node.name}:\n{str(e)}")

        self.update_queue_ui()

        # If the user's primary view was deleted, reset navigation to root safely
        if self.current_selected_node and not os.path.exists(self.current_selected_node.path):
            self.current_selected_node = self.root_node

        if self.current_selected_node:
            self.navigate_to_node(self.current_selected_node)
        else:
            self.update_chart()

    # --- SCANNING LOGIC ---
    def start_scan(self):
        directory = filedialog.askdirectory(title="Select Directory to Scan")
        if not directory: return

        self.cancel_scan = True
        if self.scan_thread and self.scan_thread.is_alive():
            self.scan_thread.join(timeout=1.0)

        self.cancel_scan = False
        self.is_scanning = True

        self.tree.delete(*self.tree.get_children())
        self.tree_nodes_map.clear()
        self.details_tree.delete(*self.details_tree.get_children())
        self.details_nodes_map.clear()

        self.queued_nodes.clear()
        self.update_queue_ui()

        self.files_scanned = 0
        self.root_node = None
        self.current_selected_node = None
        self.target_for_queue = None
        self.details_title.config(text="Scanning...")

        self.btn_scan.config(state=tk.DISABLED)
        self.btn_queue.config(state=tk.DISABLED)

        if MATPLOTLIB_AVAILABLE:
            self.ax.clear()
            self.ax.axis('off')
            self.canvas.draw()

        self.status_var.set(f"Scanning: {directory} ...")
        self.scan_thread = threading.Thread(target=self.scan_worker, args=(directory,), daemon=True)
        self.scan_thread.start()

    def scan_worker(self, start_path):
        """Asynchronous Breadth-First Search (BFS) to populate tree dynamically."""
        self.root_node = TreeNode(start_path, is_dir=True)
        self.queue.put(('ROOT_READY', self.root_node))

        # BFS Queue ensures we load the shallowest folders first for UI responsiveness
        dirs_to_scan = queue.Queue()
        dirs_to_scan.put(self.root_node)

        try:
            while not dirs_to_scan.empty() and not self.cancel_scan:
                current_node = dirs_to_scan.get()
                try:
                    with os.scandir(current_node.path) as it:
                        for entry in it:
                            if self.cancel_scan: break

                            try:
                                is_dir = entry.is_dir(follow_symlinks=False)
                                is_file = entry.is_file(follow_symlinks=False)
                                if not is_dir and not is_file: continue

                                child = TreeNode(entry.path, is_dir, parent=current_node)
                                with current_node.lock:
                                    current_node.children.append(child)

                                if is_dir:
                                    dirs_to_scan.put(child)
                                else:
                                    # Add file size to folder, which automatically bubbles to root
                                    size = entry.stat(follow_symlinks=False).st_size
                                    child.add_size(size)

                            except (PermissionError, OSError):
                                child = TreeNode(entry.path, is_dir=False, parent=current_node)
                                child.access_denied = True
                                with current_node.lock:
                                    current_node.children.append(child)

                            self.files_scanned += 1
                except (PermissionError, OSError):
                    current_node.access_denied = True

        except Exception as e:
            self.queue.put(('ERROR', str(e)))
        finally:
            if not self.cancel_scan:
                self.queue.put(('DONE', None))

    def _check_queue(self):
        """Polls messages from background scanning thread."""
        try:
            while True:
                msg_type, data = self.queue.get_nowait()
                if msg_type == 'ROOT_READY':
                    self._render_root(data)
                elif msg_type == 'DONE':
                    self.is_scanning = False
                    self.status_var.set(f"Scan complete. Total size: {format_size(self.root_node.size)}")
                    self.btn_scan.config(state=tk.NORMAL)
                    self._populate_open_folders("") # Clean up any remaining dummies
                    self._sort_treeview_items("") # Final snap-to-sort
                    self.update_chart()
                elif msg_type == 'ERROR':
                    self.status_var.set(f"Error: {data}")
                    self.btn_scan.config(state=tk.NORMAL)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._check_queue)

    def _periodic_ui_update(self):
        """Updates the sizes visually in the UI while the background thread runs."""
        if self.is_scanning and self.root_node:
            self._update_visible_node_sizes("")
            self._populate_open_folders("") # Auto-inject newly found children into open folders
            self.status_var.set(f"Scanning... Found {self.files_scanned} files. Discovered size: {format_size(self.root_node.size)}")

            if self.current_selected_node:
                self.update_chart()

        self.root.after(1000, self._periodic_ui_update) # Loop every second

    def _render_root(self, root_node):
        type_str = "Folder (Access Denied)" if root_node.access_denied else "Drive/Folder"
        root_id = self.tree.insert("", "end", text=root_node.name,
                                   values=(format_size(root_node.size), type_str, root_node.path), open=True)
        self.tree_nodes_map[root_id] = root_node
        self.tree.insert(root_id, "end", text="dummy")
        self.tree.selection_set(root_id)

    def _update_visible_node_sizes(self, parent_id):
        """Recursively checks visible UI elements and updates text if the background thread increased their size."""
        children = self.tree.get_children(parent_id)
        for child_id in children:
            if self.tree.item(child_id, "text") == "dummy": continue

            node = self.tree_nodes_map.get(child_id)
            if node:
                current_size_str = format_size(node.size)
                vals = list(self.tree.item(child_id, "values"))
                if vals and vals[0] != current_size_str:
                    vals[0] = current_size_str
                    self.tree.item(child_id, values=vals)

            if self.tree.item(child_id, "open"):
                self._update_visible_node_sizes(child_id)

    def _populate_open_folders(self, parent_id=""):
        """Robustly populates open folders, avoiding Tkinter focus bugs on certain OSes."""
        for child_id in self.tree.get_children(parent_id):
            is_open = self.tree.item(child_id, "open")
            children = self.tree.get_children(child_id)
            has_dummy = len(children) == 1 and self.tree.item(children[0], "text") == "dummy"

            if is_open:
                node = self.tree_nodes_map.get(child_id)
                if node:
                    with node.lock:
                        node_children_copy = list(node.children)

                    # Keep the dummy if we are still scanning and haven't found children yet
                    if has_dummy and len(node_children_copy) == 0 and self.is_scanning:
                        pass
                    else:
                        existing = {self.tree_nodes_map[c].path for c in children if c in self.tree_nodes_map}
                        for child_node in node_children_copy:
                            if child_node.path not in existing:
                                self._insert_node_to_tree(child_id, child_node)

                        if has_dummy:
                            self.tree.delete(children[0])

                self._populate_open_folders(child_id)

    def _insert_node_to_tree(self, parent_id, node):
        type_str = "Folder" if node.is_dir else "File"
        if node.access_denied: type_str += " (Denied)"

        child_id = self.tree.insert(parent_id, "end", text=node.name,
                                    values=(format_size(node.size), type_str, node.path))
        self.tree_nodes_map[child_id] = node
        if node.is_dir:
            self.tree.insert(child_id, "end", text="dummy")
        return child_id

    def on_tree_expand(self, event):
        """Triggered when a user clicks the '+' to expand a folder."""
        self._populate_open_folders("")

        # If the scan is already completely finished, immediately re-sort
        if not self.is_scanning:
            self._sort_treeview_items("")

    def on_tree_select(self, event):
        selected = self.tree.selection()
        if selected:
            self.btn_queue.config(state=tk.NORMAL)
            self.current_selected_node = self.tree_nodes_map.get(selected[0])
            self.target_for_queue = self.current_selected_node
            self.update_chart()
        else:
            self.btn_queue.config(state=tk.DISABLED)
            self.target_for_queue = None

    def _sort_treeview_items(self, parent_id):
        """Forces the Tkinter treeview to visually re-arrange items by size."""
        children = self.tree.get_children(parent_id)

        def get_size(item_id):
            if self.tree.item(item_id, "text") == "dummy": return -1
            node = self.tree_nodes_map.get(item_id)
            return node.size if node else 0

        sorted_children = sorted(children, key=get_size, reverse=True)
        for index, child_id in enumerate(sorted_children):
            self.tree.move(child_id, parent_id, index)
            if self.tree.item(child_id, "open"):
                self._sort_treeview_items(child_id)

if __name__ == "__main__":
    root = tk.Tk()
    app = DiskAnalyzerApp(root)
    root.mainloop()