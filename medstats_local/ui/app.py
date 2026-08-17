from __future__ import annotations

import hashlib
import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable

import pandas as pd

from medstats_local.config import AppPaths, is_icloud_path
from medstats_local.database import Database
from medstats_local.engines.charts import ChartEngine
from medstats_local.engines.r_code import RCodeGenerator
from medstats_local.engines.rules import GuidedInterviewEngine
from medstats_local.engines.sample_size import SampleSizeEngine
from medstats_local.engines.statistics import METHOD_LABELS, StatisticalEngine
from medstats_local.engines.validation import DataValidationEngine
from medstats_local.models import ANALYSIS_CLASSIFICATIONS, STUDY_STAGES
from medstats_local.samples import ensure_sample_projects
from medstats_local.services.backup_service import BackupService
from medstats_local.services.data_service import load_tabular
from medstats_local.services.exchange_service import ProjectExchangeService
from medstats_local.services.project_service import ProjectService
from medstats_local.ui.formatters import format_sample_size_report


BG = "#F4F7FA"
CARD = "#FFFFFF"
INK = "#172033"
MUTED = "#526174"
BLUE = "#315E8A"
TEAL = "#2E6F68"
WARN = "#9A5B13"
ERROR = "#A33A3A"


def pretty(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def set_text(widget: tk.Text, value: str) -> None:
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", value)
    widget.configure(state="disabled")


def add_labeled_entry(parent: tk.Widget, row: int, label: str, variable: tk.StringVar, width: int = 56) -> ttk.Entry:
    ttk.Label(parent, text=label).grid(row=row, column=0, sticky="nw", padx=(0, 12), pady=6)
    entry = ttk.Entry(parent, textvariable=variable, width=width)
    entry.grid(row=row, column=1, sticky="ew", pady=6)
    return entry


class MedStudyApp(tk.Tk):
    def __init__(self, paths: AppPaths):
        super().__init__()
        self.paths = paths
        self.paths.ensure()
        self.database = Database(paths.database)
        self.projects = ProjectService(self.database)
        ensure_sample_projects(self.projects)
        self.backups = BackupService(self.database, paths)
        self.exchange = ProjectExchangeService(self.database, self.projects, paths)
        self.title("MedStudy Local — 研究設計・症例数・統計解析")
        self.geometry("1240x780")
        self.minsize(1040, 680)
        self.configure(bg=BG)
        self._configure_style()
        self._build_home()
        self.refresh_projects()

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BG, foreground=INK, font=("Helvetica", 13))
        style.configure("Card.TLabel", background=CARD, foreground=INK, font=("Helvetica", 13))
        style.configure("Title.TLabel", background=BG, foreground=INK, font=("Helvetica", 27, "bold"))
        style.configure("Heading.TLabel", background=CARD, foreground=INK, font=("Helvetica", 19, "bold"))
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("Helvetica", 12))
        style.configure("Primary.TButton", font=("Helvetica", 14, "bold"), padding=(16, 12))
        style.configure("TButton", font=("Helvetica", 12), padding=(10, 7))
        style.configure("Treeview", font=("Helvetica", 12), rowheight=30)
        style.configure("Treeview.Heading", font=("Helvetica", 11, "bold"))
        style.configure("TNotebook.Tab", font=("Helvetica", 12), padding=(14, 8))

    def _build_home(self) -> None:
        root = ttk.Frame(self, padding=24)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="MedStudy Local", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            root,
            text="研究の計画から解析まで、患者データを外部へ送らずに支援します。",
        ).pack(anchor="w", pady=(4, 16))
        security = tk.Label(
            root,
            text="🔒 完全ローカル動作：外部API・テレメトリーなし　　患者識別情報は可能な限り読み込む前に削除してください。",
            bg="#E7F2EF",
            fg="#174B45",
            font=("Helvetica", 12, "bold"),
            padx=14,
            pady=11,
            anchor="w",
        )
        security.pack(fill="x", pady=(0, 16))

        modes = ttk.Frame(root)
        modes.pack(fill="x", pady=(0, 18))
        left = ttk.Frame(modes, style="Card.TFrame", padding=18)
        right = ttk.Frame(modes, style="Card.TFrame", padding=18)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        ttk.Label(left, text="A　研究設計・症例数設計", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            left,
            text="普段の言葉から一問ずつ研究を整理し、解析計画を版管理します。",
            style="Muted.TLabel",
            wraplength=480,
        ).pack(anchor="w", pady=(7, 14))
        ttk.Button(left, text="選択中の研究を設計する", style="Primary.TButton", command=self.open_selected_project).pack(anchor="w")
        ttk.Label(right, text="B　ローカル統計解析", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            right,
            text="研究と確定計画を確認してから、CSV・Excelをローカル解析します。",
            style="Muted.TLabel",
            wraplength=480,
        ).pack(anchor="w", pady=(7, 14))
        ttk.Button(right, text="選択中の研究で解析する", style="Primary.TButton", command=self.open_analysis).pack(anchor="w")

        list_card = ttk.Frame(root, style="Card.TFrame", padding=14)
        list_card.pack(fill="both", expand=True)
        header = ttk.Frame(list_card, style="Card.TFrame")
        header.pack(fill="x", pady=(0, 9))
        ttk.Label(header, text="研究プロジェクト", style="Heading.TLabel").pack(side="left")
        ttk.Button(header, text="＋ 新しい研究", command=self.new_project).pack(side="right")
        columns = ("study_id", "name", "design", "stage", "updated", "plan", "analysis")
        self.project_tree = ttk.Treeview(list_card, columns=columns, show="headings", selectmode="browse")
        headings = {
            "study_id": "研究ID",
            "name": "研究名",
            "design": "研究デザイン",
            "stage": "現在の段階",
            "updated": "最終更新",
            "plan": "解析計画",
            "analysis": "解析",
        }
        widths = {"study_id": 150, "name": 265, "design": 130, "stage": 130, "updated": 150, "plan": 145, "analysis": 90}
        for column in columns:
            self.project_tree.heading(column, text=headings[column])
            self.project_tree.column(column, width=widths[column], minwidth=80)
        scrollbar = ttk.Scrollbar(list_card, orient="vertical", command=self.project_tree.yview)
        self.project_tree.configure(yscrollcommand=scrollbar.set)
        self.project_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.project_tree.bind("<Double-1>", lambda _event: self.open_selected_project())

        actions = ttk.Frame(root)
        actions.pack(fill="x", pady=(12, 0))
        for text, command in (
            ("研究を開く", self.open_selected_project),
            ("更新", self.refresh_projects),
            ("プロジェクト書出し", self.export_project),
            ("プロジェクト取込", self.import_project),
            ("暗号化バックアップ", self.create_backup),
            ("バックアップから復元", self.restore_backup),
        ):
            ttk.Button(actions, text=text, command=command).pack(side="left", padx=(0, 8))

    def selected_project_id(self) -> str | None:
        selection = self.project_tree.selection()
        return selection[0] if selection else None

    def refresh_projects(self) -> None:
        current = self.selected_project_id()
        for item in self.project_tree.get_children():
            self.project_tree.delete(item)
        for project in self.projects.list_projects():
            self.project_tree.insert(
                "",
                "end",
                iid=project["id"],
                values=(
                    project["study_id"],
                    project["name"],
                    project["design"] or "未設定",
                    project["stage"],
                    project["updated_at"].replace("T", " ")[:16],
                    project["plan_status"],
                    project["analysis_status"],
                ),
            )
        if current and self.project_tree.exists(current):
            self.project_tree.selection_set(current)

    def new_project(self) -> None:
        dialog = NewProjectDialog(self)
        self.wait_window(dialog)
        if not dialog.result:
            return
        try:
            project = self.projects.create_project(**dialog.result)
            if project["idea"]:
                self.projects.add_brainstorm_entry(project["id"], "user", project["idea"], "initial_idea")
            self.refresh_projects()
            self.project_tree.selection_set(project["id"])
            ProjectWindow(self, project["id"])
        except Exception as exc:
            messagebox.showerror("作成できませんでした", str(exc), parent=self)

    def open_selected_project(self) -> None:
        project_id = self.selected_project_id()
        if not project_id:
            messagebox.showinfo("研究を選択してください", "一覧から研究を1件選ぶか、新しい研究を作成してください。", parent=self)
            return
        ProjectWindow(self, project_id)

    def open_analysis(self) -> None:
        project_id = self.selected_project_id()
        if not project_id:
            messagebox.showwarning("研究の選択が必要です", "統計解析を開始する前に、対象の研究プロジェクトを選択してください。", parent=self)
            return
        AnalysisWindow(self, project_id)

    def export_project(self) -> None:
        project_id = self.selected_project_id()
        if not project_id:
            messagebox.showinfo("研究を選択してください", "書き出す研究を一覧から選択してください。", parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".msproj", filetypes=[("MedStudyプロジェクト", "*.msproj")])
        if not path:
            return
        try:
            result = self.exchange.export_project(project_id, Path(path))
            messagebox.showinfo("書き出しました", f"共通プロジェクト形式へ保存しました。\n{result}\n\n元データ本体は含まれません。", parent=self)
        except Exception as exc:
            messagebox.showerror("書き出せませんでした", str(exc), parent=self)

    def import_project(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("MedStudyプロジェクト", "*.msproj")])
        if not path:
            return
        try:
            project = self.exchange.import_project(Path(path))
            self.refresh_projects()
            self.project_tree.selection_set(project["id"])
            messagebox.showinfo("取り込みました", "新しい研究IDを付けて取り込みました。元データの参照先は別途確認してください。", parent=self)
        except Exception as exc:
            messagebox.showerror("取り込めませんでした", str(exc), parent=self)

    def create_backup(self) -> None:
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".msbackup", filetypes=[("暗号化バックアップ", "*.msbackup")])
        if not path:
            return
        password = simpledialog.askstring("バックアップ用パスワード", "12文字以上のパスワードを入力してください。\nこのパスワードは保存されません。", show="*", parent=self)
        if password is None:
            return
        confirmation = simpledialog.askstring("パスワードの確認", "同じパスワードをもう一度入力してください。", show="*", parent=self)
        if confirmation != password:
            messagebox.showerror("不一致", "パスワードが一致しません。", parent=self)
            return
        try:
            result = self.backups.create_encrypted_backup(Path(path), password)
            messagebox.showinfo("バックアップ完了", f"暗号化して保存しました。\n{result}\n\n元データファイル本体は含まれません。", parent=self)
        except Exception as exc:
            messagebox.showerror("バックアップ失敗", str(exc), parent=self)

    def restore_backup(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("暗号化バックアップ", "*.msbackup")])
        if not path:
            return
        if not messagebox.askyesno(
            "復元の確認",
            "現在のプロジェクト情報をバックアップ内容で置き換えます。\n復元直前のDBはローカルに退避します。続けますか？",
            icon="warning",
            parent=self,
        ):
            return
        password = simpledialog.askstring("バックアップ用パスワード", "バックアップ作成時のパスワードを入力してください。", show="*", parent=self)
        if password is None:
            return
        try:
            recovery = self.backups.restore_encrypted_backup(Path(path), password)
            self.refresh_projects()
            messagebox.showinfo("復元完了", f"復元しました。復元前DBの退避先:\n{recovery}", parent=self)
        except Exception as exc:
            messagebox.showerror("復元失敗", str(exc), parent=self)


class NewProjectDialog(tk.Toplevel):
    def __init__(self, parent: MedStudyApp):
        super().__init__(parent)
        self.title("新しい研究プロジェクト")
        self.geometry("650x480")
        self.transient(parent)
        self.grab_set()
        self.result: dict[str, str] | None = None
        frame = ttk.Frame(self, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="新しい研究", style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text="患者名・診療録番号などの識別情報は入力しないでください。", foreground=ERROR).pack(anchor="w", pady=(4, 14))
        ttk.Label(frame, text="研究名（必須）").pack(anchor="w")
        self.name = ttk.Entry(frame)
        self.name.pack(fill="x", pady=(4, 12))
        ttk.Label(frame, text="研究アイデア（普段の言葉で入力できます）").pack(anchor="w")
        self.idea = tk.Text(frame, height=7, wrap="word", font=("Helvetica", 13))
        self.idea.pack(fill="both", expand=True, pady=(4, 12))
        ttk.Label(frame, text="研究デザイン（未定なら空欄で構いません）").pack(anchor="w")
        self.design = ttk.Entry(frame)
        self.design.pack(fill="x", pady=(4, 14))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="キャンセル", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="作成", style="Primary.TButton", command=self.submit).pack(side="right", padx=(0, 8))
        self.name.focus_set()

    def submit(self) -> None:
        if not self.name.get().strip():
            messagebox.showwarning("研究名が必要です", "研究名を入力してください。", parent=self)
            return
        self.result = {"name": self.name.get().strip(), "idea": self.idea.get("1.0", "end").strip(), "design": self.design.get().strip()}
        self.destroy()


class ProjectWindow(tk.Toplevel):
    def __init__(self, app: MedStudyApp, project_id: str):
        super().__init__(app)
        self.app = app
        self.service = app.projects
        self.project_id = project_id
        self.interview = GuidedInterviewEngine()
        self.sample_engine = SampleSizeEngine()
        self.title("研究設計 — MedStudy Local")
        self.geometry("1180x800")
        self.minsize(980, 680)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.container = ttk.Frame(self, padding=18)
        self.container.pack(fill="both", expand=True)
        self.header = ttk.Label(self.container, style="Title.TLabel")
        self.header.pack(anchor="w")
        self.subheader = ttk.Label(self.container)
        self.subheader.pack(anchor="w", pady=(3, 10))
        self.notebook = ttk.Notebook(self.container)
        self.notebook.pack(fill="both", expand=True)
        self._build_overview()
        self._build_brainstorm()
        self._build_plan()
        self._build_sample_size()
        self._build_history()
        self.load_project()

    def _build_overview(self) -> None:
        tab = ttk.Frame(self.notebook, padding=18)
        self.notebook.add(tab, text="現在の研究設計")
        tab.columnconfigure(1, weight=1)
        self.ovars = {key: tk.StringVar() for key in ("name", "stage", "purpose", "hypothesis", "design", "primary_outcome", "secondary_outcomes")}
        add_labeled_entry(tab, 0, "研究名", self.ovars["name"])
        ttk.Label(tab, text="現在の段階").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=6)
        ttk.Combobox(tab, textvariable=self.ovars["stage"], values=STUDY_STAGES, state="readonly").grid(row=1, column=1, sticky="ew", pady=6)
        add_labeled_entry(tab, 2, "研究目的", self.ovars["purpose"])
        add_labeled_entry(tab, 3, "研究仮説", self.ovars["hypothesis"])
        add_labeled_entry(tab, 4, "研究デザイン", self.ovars["design"])
        add_labeled_entry(tab, 5, "主要評価項目", self.ovars["primary_outcome"])
        add_labeled_entry(tab, 6, "副次評価項目", self.ovars["secondary_outcomes"])
        ttk.Label(tab, text="※ 専門用語が未定でも、まず普段の言葉で保存できます。壁打ち画面で一問ずつ整理します。", foreground=MUTED).grid(row=7, column=0, columnspan=2, sticky="w", pady=(10, 16))
        ttk.Button(tab, text="研究設計を保存", style="Primary.TButton", command=self.save_overview).grid(row=8, column=1, sticky="e")

    def _build_brainstorm(self) -> None:
        tab = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(tab, text="一問ずつ壁打ち")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        self.chat = tk.Text(tab, wrap="word", state="disabled", font=("Helvetica", 13), padx=12, pady=12)
        self.chat.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(tab, command=self.chat.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.chat.configure(yscrollcommand=scrollbar.set)
        question_card = ttk.Frame(tab, style="Card.TFrame", padding=14)
        question_card.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        question_card.columnconfigure(0, weight=1)
        self.question_label = ttk.Label(question_card, text="", style="Card.TLabel", font=("Helvetica", 15, "bold"), wraplength=920)
        self.question_label.grid(row=0, column=0, sticky="w")
        self.why_label = ttk.Label(question_card, text="", style="Muted.TLabel", wraplength=920)
        self.why_label.grid(row=1, column=0, sticky="w", pady=(5, 10))
        self.answer_entry = ttk.Entry(question_card, font=("Helvetica", 13))
        self.answer_entry.grid(row=2, column=0, sticky="ew")
        buttons = ttk.Frame(question_card, style="Card.TFrame")
        buttons.grid(row=3, column=0, sticky="e", pady=(9, 0))
        ttk.Button(buttons, text="分からない", command=lambda: self.answer_question("分からない")).pack(side="left", padx=(0, 7))
        ttk.Button(buttons, text="回答を保存して次へ", style="Primary.TButton", command=self.answer_question).pack(side="left")
        ttk.Button(tab, text="現在の実現可能性を確認", command=self.show_assessment).grid(row=2, column=0, sticky="w", pady=(10, 0))

    def _build_plan(self) -> None:
        tab = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(tab, text="解析計画・版管理")
        tab.columnconfigure(1, weight=1)
        self.plan_widgets: dict[str, tk.Text] = {}
        fields = (
            ("primary_analysis", "第一候補（主解析）", 3),
            ("alternative_analyses", "代替候補", 2),
            ("can_answer", "この方法で分かること", 2),
            ("cannot_answer", "この方法では分からないこと", 2),
            ("assumptions", "必要な仮定・モデル診断", 2),
            ("missing_plan", "欠測値への対応", 2),
            ("sensitivity_analyses", "感度分析", 2),
            ("biases", "注意すべき偏り", 2),
            ("secondary_analyses", "副次解析", 2),
            ("statistician_questions", "統計家に確認すべき事項", 2),
        )
        canvas = tk.Canvas(tab, background=BG, highlightthickness=0)
        scroll = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
        form = ttk.Frame(canvas)
        form.columnconfigure(1, weight=1)
        window_id = canvas.create_window((0, 0), window=form, anchor="nw")
        form.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window_id, width=e.width))
        canvas.grid(row=0, column=0, columnspan=2, sticky="nsew")
        scroll.grid(row=0, column=2, sticky="ns")
        tab.rowconfigure(0, weight=1)
        for row, (key, label, height) in enumerate(fields):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="nw", padx=(0, 12), pady=5)
            widget = tk.Text(form, height=height, wrap="word", font=("Helvetica", 12))
            widget.grid(row=row, column=1, sticky="ew", pady=5)
            self.plan_widgets[key] = widget
        row = len(fields)
        ttk.Label(form, text="必要なデータ項目").grid(row=row, column=0, sticky="nw", padx=(0, 12), pady=5)
        variable_frame = ttk.Frame(form)
        variable_frame.grid(row=row, column=1, sticky="ew", pady=5)
        ttk.Label(variable_frame, text="1行ごとに：役割 | 変数名 | 型 | 必須(はい/いいえ) | 下限 | 上限 | 許容値(;区切り)", foreground=MUTED).pack(anchor="w")
        self.variables_text = tk.Text(variable_frame, height=6, wrap="none", font=("Menlo", 11))
        self.variables_text.pack(fill="x", pady=(4, 0))
        self.plan_versions_label = ttk.Label(form, text="", foreground=BLUE)
        self.plan_versions_label.grid(row=row + 1, column=1, sticky="w", pady=(8, 4))
        buttons = ttk.Frame(form)
        buttons.grid(row=row + 2, column=1, sticky="e", pady=(8, 18))
        ttk.Button(buttons, text="下書きを保存", command=self.save_plan).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="解析計画を確定", style="Primary.TButton", command=self.finalize_plan).pack(side="left")

    def _build_sample_size(self) -> None:
        tab = ttk.Frame(self.notebook, padding=18)
        self.notebook.add(tab, text="症例数設計")
        tab.columnconfigure(1, weight=1)
        self.ss_method = tk.StringVar(value="独立2群の平均値")
        ttk.Label(tab, text="計算方法").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=6)
        combo = ttk.Combobox(tab, textvariable=self.ss_method, state="readonly", values=("独立2群の平均値", "対応のある平均値", "独立2群の割合"))
        combo.grid(row=0, column=1, sticky="ew", pady=6)
        combo.bind("<<ComboboxSelected>>", lambda _e: self.update_ss_labels())
        self.ss_labels = [ttk.Label(tab), ttk.Label(tab)]
        self.ss_values = [tk.StringVar(value="5"), tk.StringVar(value="10")]
        for index in range(2):
            self.ss_labels[index].grid(row=index + 1, column=0, sticky="w", padx=(0, 12), pady=6)
            ttk.Entry(tab, textvariable=self.ss_values[index]).grid(row=index + 1, column=1, sticky="ew", pady=6)
        self.alpha = tk.StringVar(value="0.05")
        self.power = tk.StringVar(value="0.80")
        self.dropout = tk.StringVar(value="0.10")
        add_labeled_entry(tab, 3, "有意水準（通常0.05）", self.alpha)
        add_labeled_entry(tab, 4, "検出力（通常0.80または0.90）", self.power)
        add_labeled_entry(tab, 5, "脱落率（例 10% は0.10）", self.dropout)
        ttk.Label(
            tab,
            text="値が分からない場合：先行研究、過去の集計、臨床的に意味のある差、複数仮定の感度分析を検討してください。勝手な仮定は保存しないでください。",
            foreground=MUTED,
            wraplength=850,
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 10))
        ttk.Button(tab, text="症例数を計算して保存", style="Primary.TButton", command=self.calculate_sample_size).grid(row=7, column=1, sticky="e")
        self.ss_output_tabs = ttk.Notebook(tab)
        self.ss_output_tabs.grid(row=8, column=0, columnspan=2, sticky="nsew", pady=(12, 0))
        summary_tab = ttk.Frame(self.ss_output_tabs)
        r_code_tab = ttk.Frame(self.ss_output_tabs)
        raw_tab = ttk.Frame(self.ss_output_tabs)
        self.ss_output_tabs.add(summary_tab, text="1. 症例数の結果")
        self.ss_output_tabs.add(r_code_tab, text="2. RStudio用再現コード")
        self.ss_output_tabs.add(raw_tab, text="3. 構造化データ")
        self.ss_result = tk.Text(summary_tab, height=18, state="disabled", wrap="word", font=("Helvetica", 12))
        self.ss_result.pack(fill="both", expand=True)
        self.ss_r_code = tk.Text(r_code_tab, height=18, state="disabled", wrap="none", font=("Menlo", 11))
        self.ss_r_code.pack(fill="both", expand=True)
        self.ss_raw_result = tk.Text(raw_tab, height=18, state="disabled", wrap="none", font=("Menlo", 11))
        self.ss_raw_result.pack(fill="both", expand=True)
        tab.rowconfigure(8, weight=1)
        self.update_ss_labels()

    def _build_history(self) -> None:
        tab = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(tab, text="更新履歴")
        self.history_text = tk.Text(tab, state="disabled", wrap="word", font=("Helvetica", 12))
        self.history_text.pack(fill="both", expand=True)

    def load_project(self) -> None:
        project = self.service.get_project(self.project_id)
        self.header.configure(text=project["name"])
        self.subheader.configure(text=f"研究ID: {project['study_id']}　｜　段階: {project['stage']}　｜　解析計画: {project['plan_status']}")
        for key, variable in self.ovars.items():
            variable.set(project.get(key, ""))
        draft = project["plan_draft"]
        for key, widget in self.plan_widgets.items():
            widget.delete("1.0", "end")
            widget.insert("1.0", str(draft.get(key, "")))
        self.variables_text.delete("1.0", "end")
        for spec in project["required_variables"]:
            self.variables_text.insert(
                "end",
                " | ".join(
                    (
                        str(spec.get("role", "")),
                        str(spec.get("name", "")),
                        str(spec.get("data_type", "")),
                        "はい" if spec.get("required", True) else "いいえ",
                        "" if spec.get("minimum") is None else str(spec["minimum"]),
                        "" if spec.get("maximum") is None else str(spec["maximum"]),
                        ";".join(str(x) for x in spec.get("allowed_values", [])),
                    )
                ) + "\n",
            )
        plans = self.service.list_plan_versions(self.project_id)
        self.plan_versions_label.configure(text="確定済み: " + ("、".join(f"Version {p['version']}（{p['finalized_at'][:16]}）" for p in plans) if plans else "なし"))
        self.refresh_chat()
        history = self.service.project_history(self.project_id)
        set_text(self.history_text, "\n".join(f"{row['created_at'][:19]}　{row['action']}　{row['details']}" for row in history))

    def save_overview(self) -> None:
        try:
            self.service.update_project(self.project_id, **{key: value.get().strip() for key, value in self.ovars.items()})
            self.load_project()
            messagebox.showinfo("保存しました", "研究設計をローカルDBへ保存しました。", parent=self)
        except Exception as exc:
            messagebox.showerror("保存できませんでした", str(exc), parent=self)

    def refresh_chat(self) -> None:
        entries = self.service.list_brainstorm_entries(self.project_id)
        lines = []
        for entry in entries:
            label = {"user": "あなた", "assistant": "支援", "system": "案内"}[entry["role"]]
            lines.append(f"【{label}】 {entry['content']}\n")
        set_text(self.chat, "\n".join(lines))
        self.chat.see("end")
        project = self.service.get_project(self.project_id)
        question = self.interview.next_question(project["structured_design"])
        if question:
            self.current_question = question
            self.question_label.configure(text=question["question"])
            self.why_label.configure(text="なぜ聞くのか：" + question["why"])
            self.answer_entry.configure(state="normal")
        else:
            self.current_question = None
            self.question_label.configure(text="基本質問への回答が一通りそろいました。")
            self.why_label.configure(text="「現在の実現可能性を確認」から、条件・改善案・注意点を確認してください。")
            self.answer_entry.configure(state="disabled")

    def answer_question(self, preset: str | None = None) -> None:
        if not self.current_question:
            return
        answer = preset if isinstance(preset, str) else self.answer_entry.get().strip()
        if not answer:
            messagebox.showinfo("回答を入力してください", "分からない場合は「分からない」を選べます。", parent=self)
            return
        try:
            question = self.current_question
            entries = self.service.list_brainstorm_entries(self.project_id)
            if not entries or entries[-1].get("question_key") != question["key"] or entries[-1]["role"] != "assistant":
                self.service.add_brainstorm_entry(self.project_id, "assistant", question["question"] + "\n" + question["why"], question["key"])
            self.service.answer_guided_question(self.project_id, question["key"], answer)
            self.answer_entry.delete(0, "end")
            self.refresh_chat()
        except Exception as exc:
            messagebox.showerror("保存できませんでした", str(exc), parent=self)

    def show_assessment(self) -> None:
        project = self.service.get_project(self.project_id)
        assessment = self.interview.assess(project["structured_design"])
        lines = [
            f"判定：{assessment['classification']}",
            f"理由：{assessment['reason']}",
        ]
        for key, title in (("conditions", "必要な条件"), ("improvements", "改善案"), ("alternatives", "代替案"), ("warnings", "注意すべき点"), ("missing_questions", "未決定事項")):
            values = assessment[key]
            if values:
                lines.append(f"\n{title}:\n" + "\n".join(f"・{value}" for value in values))
        lines.append("\n" + assessment["important_note"])
        messagebox.showinfo("実現可能性のルール判定", "\n".join(lines), parent=self)

    def _collect_plan(self) -> dict[str, Any]:
        return {key: widget.get("1.0", "end").strip() for key, widget in self.plan_widgets.items()}

    def _parse_variables(self) -> list[dict[str, Any]]:
        specs = []
        for line_number, line in enumerate(self.variables_text.get("1.0", "end").splitlines(), start=1):
            if not line.strip():
                continue
            parts = [part.strip() for part in line.split("|")]
            if len(parts) < 3:
                raise ValueError(f"必要データ項目の{line_number}行目は、少なくとも「役割 | 変数名 | 型」で入力してください。")
            parts += [""] * (7 - len(parts))
            try:
                minimum = float(parts[4]) if parts[4] else None
                maximum = float(parts[5]) if parts[5] else None
            except ValueError as exc:
                raise ValueError(f"必要データ項目の{line_number}行目の下限・上限は数値で入力してください。") from exc
            specs.append(
                {
                    "role": parts[0],
                    "name": parts[1],
                    "data_type": parts[2],
                    "required": parts[3].lower() not in {"いいえ", "no", "false", "0"},
                    "minimum": minimum,
                    "maximum": maximum,
                    "allowed_values": [value.strip() for value in parts[6].split(";") if value.strip()],
                }
            )
        return specs

    def save_plan(self, silent: bool = False) -> None:
        try:
            self.service.save_plan_draft(self.project_id, self._collect_plan(), self._parse_variables())
            self.load_project()
            if not silent:
                messagebox.showinfo("下書きを保存しました", "確定前の解析計画として保存しました。", parent=self)
        except Exception as exc:
            messagebox.showerror("保存できませんでした", str(exc), parent=self)

    def finalize_plan(self) -> None:
        plan = self._collect_plan()
        try:
            variables = self._parse_variables()
            latest = self.service.latest_plan(self.project_id)
            if latest:
                major = messagebox.askyesno(
                    "変更区分",
                    f"現在の確定版はVersion {latest['version']}です。\n\n主解析など重要な変更なら「はい」（メジャー更新）、定義や説明の修正なら「いいえ」（マイナー更新）を選んでください。",
                    parent=self,
                )
                change_type = "major" if major else "minor"
                summary = simpledialog.askstring("変更理由", "確定済み計画から何を変更したか入力してください。", parent=self)
                if summary is None:
                    return
            else:
                change_type, summary = "initial", "初回確定"
            if not messagebox.askyesno(
                "解析計画を確定しますか？",
                "確定した内容は上書きできません。次の変更は新しいVersionとして保存されます。",
                icon="warning",
                parent=self,
            ):
                return
            self.service.save_plan_draft(self.project_id, plan, variables)
            finalized = self.service.finalize_plan(self.project_id, plan, summary, change_type)
            self.load_project()
            messagebox.showinfo("確定しました", f"解析計画 Version {finalized['version']} として確定しました。", parent=self)
        except Exception as exc:
            messagebox.showerror("確定できませんでした", str(exc), parent=self)

    def update_ss_labels(self) -> None:
        labels = {
            "独立2群の平均値": ("検出したい群間差", "共通標準偏差"),
            "対応のある平均値": ("検出したい平均変化量", "個人内の差の標準偏差"),
            "独立2群の割合": ("群1の予想割合（0〜1）", "群2の予想割合（0〜1）"),
        }[self.ss_method.get()]
        for widget, text in zip(self.ss_labels, labels):
            widget.configure(text=text)

    def calculate_sample_size(self) -> None:
        try:
            a, b = (float(value.get()) for value in self.ss_values)
            alpha, power, dropout = float(self.alpha.get()), float(self.power.get()), float(self.dropout.get())
            method = self.ss_method.get()
            if method == "独立2群の平均値":
                result = self.sample_engine.two_sample_means(a, b, alpha, power, dropout)
            elif method == "対応のある平均値":
                result = self.sample_engine.paired_means(a, b, alpha, power, dropout)
            else:
                result = self.sample_engine.two_proportions(a, b, alpha, power, dropout)
            inputs = result["inputs"]
            stored_result = {key: value for key, value in result.items() if key != "code"}
            self.service.save_sample_size(
                self.project_id, result["method"], inputs, stored_result, result["code"]
            )
            set_text(self.ss_result, format_sample_size_report(result))
            set_text(self.ss_r_code, str(result.get("code", "")))
            set_text(self.ss_raw_result, pretty(stored_result))
            self.ss_output_tabs.select(0)
            self.load_project()
        except Exception as exc:
            messagebox.showerror("計算できませんでした", str(exc), parent=self)

    def close(self) -> None:
        self.app.refresh_projects()
        self.destroy()


class MappingDialog(tk.Toplevel):
    def __init__(self, parent: tk.Toplevel, specs: list[dict[str, Any]], columns: list[str]):
        super().__init__(parent)
        self.title("解析計画の変数とデータ列の対応")
        self.geometry("820x620")
        self.transient(parent)
        self.grab_set()
        self.result: dict[str, str] | None = None
        frame = ttk.Frame(self, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="変数の対応づけ", style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text="解析計画上の変数ごとに、実際のデータ列を選択してください。未対応のまま解析方法は変更しません。", wraplength=760).pack(anchor="w", pady=(5, 12))
        canvas = tk.Canvas(frame, background=BG, highlightthickness=0)
        scroll = ttk.Scrollbar(frame, command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.columnconfigure(3, weight=1)
        window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window_id, width=e.width))
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        for col, title in enumerate(("役割", "計画上の変数", "型", "実データの列")):
            ttk.Label(inner, text=title, font=("Helvetica", 12, "bold")).grid(row=0, column=col, sticky="w", padx=6, pady=6)
        self.variables: dict[str, tk.StringVar] = {}
        for row, spec in enumerate(specs, start=1):
            name = str(spec.get("name", ""))
            ttk.Label(inner, text=str(spec.get("role", ""))).grid(row=row, column=0, sticky="w", padx=6, pady=5)
            ttk.Label(inner, text=name).grid(row=row, column=1, sticky="w", padx=6, pady=5)
            ttk.Label(inner, text=str(spec.get("data_type", ""))).grid(row=row, column=2, sticky="w", padx=6, pady=5)
            variable = tk.StringVar(value=name if name in columns else "")
            self.variables[name] = variable
            ttk.Combobox(inner, textvariable=variable, values=("", *columns), state="readonly", width=35).grid(row=row, column=3, sticky="ew", padx=6, pady=5)
        ttk.Button(frame, text="対応を保存", style="Primary.TButton", command=self.submit).pack(anchor="e", pady=(12, 0))

    def submit(self) -> None:
        self.result = {name: value.get() for name, value in self.variables.items() if value.get()}
        self.destroy()


class AnalysisWindow(tk.Toplevel):
    def __init__(self, app: MedStudyApp, project_id: str):
        super().__init__(app)
        self.app = app
        self.service = app.projects
        self.project_id = project_id
        self.project = self.service.get_project(project_id)
        self.latest_plan = self.service.latest_plan(project_id)
        self.data: pd.DataFrame | None = None
        self.data_file: dict[str, Any] | None = None
        self.mapping: dict[str, str] = {}
        self.validation: dict[str, Any] | None = None
        self.stats = StatisticalEngine()
        self.r_code_generator = RCodeGenerator()
        self.validator = DataValidationEngine()
        self.charts = ChartEngine()
        self.title("ローカル統計解析 — MedStudy Local")
        self.geometry("1220x820")
        self.minsize(1040, 700)
        self._build()

    def _build(self) -> None:
        root = ttk.Frame(self, padding=18)
        root.pack(fill="both", expand=True)
        tk.Label(root, text=self.project["name"], font=("Helvetica", 25, "bold"), bg=BG, fg=INK, anchor="w").pack(fill="x")
        tk.Label(root, text=f"主要評価項目：{self.project['primary_outcome'] or '未設定'}", font=("Helvetica", 17, "bold"), bg="#FFF4D6", fg="#6B4710", padx=12, pady=10, anchor="w").pack(fill="x", pady=(8, 8))
        plan = self.latest_plan
        info_text = (
            f"研究ID: {self.project['study_id']}　｜　研究デザイン: {self.project['design'] or '未設定'}\n"
            f"研究目的: {self.project['purpose'] or '未設定'}\n"
            f"確定済み主解析: {(plan['plan'].get('primary_analysis') if plan else '') or '確定計画なし'}\n"
            f"副次解析: {(plan['plan'].get('secondary_analyses') if plan else '') or '未設定'}　｜　感度分析: {(plan['plan'].get('sensitivity_analyses') if plan else '') or '未設定'}\n"
            f"解析計画: {('Version ' + plan['version'] + ' / 確定日 ' + plan['finalized_at'][:10]) if plan else '未確定'}"
        )
        tk.Label(root, text=info_text, bg=CARD, fg=INK, justify="left", anchor="w", padx=14, pady=10, font=("Helvetica", 12), wraplength=1120).pack(fill="x")
        if not plan:
            tk.Label(root, text="⚠ 確定済み解析計画がありません。実行する解析は計画外として記録してください。", bg="#FCE7E7", fg=ERROR, anchor="w", padx=12, pady=8).pack(fill="x", pady=(6, 0))

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, pady=(12, 0))
        intake = ttk.Frame(notebook, padding=16)
        execute = ttk.Frame(notebook, padding=16)
        notebook.add(intake, text="1. データ読込・対応・確認")
        notebook.add(execute, text="2. 解析実行・結果")
        intake.columnconfigure(0, weight=1)
        buttons = ttk.Frame(intake)
        buttons.grid(row=0, column=0, sticky="w")
        ttk.Button(buttons, text="CSV / Excelを選択", style="Primary.TButton", command=self.choose_data).pack(side="left", padx=(0, 8))
        self.map_button = ttk.Button(buttons, text="列を対応づける", command=self.map_columns, state="disabled")
        self.map_button.pack(side="left", padx=(0, 8))
        self.validate_button = ttk.Button(buttons, text="解析前チェック", command=self.validate_data, state="disabled")
        self.validate_button.pack(side="left")
        self.data_label = ttk.Label(intake, text="データ未選択", foreground=MUTED)
        self.data_label.grid(row=1, column=0, sticky="w", pady=(12, 8))
        self.validation_text = tk.Text(intake, state="disabled", wrap="word", font=("Menlo", 11))
        self.validation_text.grid(row=2, column=0, sticky="nsew")
        intake.rowconfigure(2, weight=1)

        execute.columnconfigure(1, weight=1)
        execute.rowconfigure(8, weight=1)
        self.method_label_to_key = {label: key for key, label in METHOD_LABELS.items()}
        self.analysis_method = tk.StringVar(value=METHOD_LABELS["descriptive"])
        self.classification = tk.StringVar(value="計画済み解析" if plan else "探索的解析")
        self.outcome = tk.StringVar()
        self.second = tk.StringVar()
        self.extra = tk.StringVar()
        ttk.Label(execute, text="解析方法").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=5)
        method_combo = ttk.Combobox(execute, textvariable=self.analysis_method, values=tuple(METHOD_LABELS.values()), state="readonly")
        method_combo.grid(row=0, column=1, sticky="ew", pady=5)
        method_combo.bind("<<ComboboxSelected>>", lambda _e: self.update_analysis_labels())
        ttk.Label(execute, text="計画上の分類").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=5)
        ttk.Combobox(execute, textvariable=self.classification, values=ANALYSIS_CLASSIFICATIONS, state="readonly").grid(row=1, column=1, sticky="ew", pady=5)
        self.outcome_label = ttk.Label(execute)
        self.outcome_label.grid(row=2, column=0, sticky="w", padx=(0, 12), pady=5)
        self.outcome_combo = ttk.Combobox(execute, textvariable=self.outcome, state="readonly")
        self.outcome_combo.grid(row=2, column=1, sticky="ew", pady=5)
        self.second_label = ttk.Label(execute)
        self.second_label.grid(row=3, column=0, sticky="w", padx=(0, 12), pady=5)
        self.second_combo = ttk.Combobox(execute, textvariable=self.second, state="readonly")
        self.second_combo.grid(row=3, column=1, sticky="ew", pady=5)
        self.extra_label = ttk.Label(execute)
        self.extra_label.grid(row=4, column=0, sticky="w", padx=(0, 12), pady=5)
        self.extra_entry = ttk.Entry(execute, textvariable=self.extra)
        self.extra_entry.grid(row=4, column=1, sticky="ew", pady=5)
        self.execute_button = ttk.Button(execute, text="解析を実行して保存", style="Primary.TButton", command=self.run_analysis, state="disabled")
        self.execute_button.grid(row=5, column=1, sticky="e", pady=(8, 8))
        ttk.Label(execute, text="結果（統計エンジンが返した構造化データ）", font=("Helvetica", 12, "bold")).grid(row=6, column=0, columnspan=2, sticky="w")
        self.result_text = tk.Text(execute, state="disabled", wrap="none", font=("Menlo", 10))
        self.result_text.grid(row=8, column=0, columnspan=2, sticky="nsew")
        self.update_analysis_labels()

    def choose_data(self) -> None:
        path_text = filedialog.askopenfilename(parent=self, filetypes=[("CSV / Excel", "*.csv *.xlsx *.xlsm"), ("CSV", "*.csv"), ("Excel", "*.xlsx *.xlsm")])
        if not path_text:
            return
        path = Path(path_text)
        if is_icloud_path(path):
            if not messagebox.askyesno(
                "iCloud上の元データ",
                "選択した元データはiCloud Drive上にあります。アプリはファイルを変更しませんが、iCloud自体が同期します。患者情報を含む場合はローカル専用フォルダへ移してから選ぶことを強く推奨します。続けますか？",
                icon="warning",
                parent=self,
            ):
                return
        try:
            data = load_tabular(path)
            if data.empty:
                raise ValueError("データに行がありません。")
            self.data = data
            self.data_file = self.service.register_data_file(self.project_id, path, [str(column) for column in data.columns], len(data))
            self.mapping = {}
            self.validation = None
            columns = [str(column) for column in data.columns]
            self.outcome_combo.configure(values=("", *columns))
            self.second_combo.configure(values=("", *columns))
            self.data_label.configure(text=f"{path.name}　｜　{len(data):,}行 × {len(data.columns):,}列　｜　SHA-256: {self.data_file['sha256'][:12]}…")
            self.map_button.configure(state="normal")
            self.validate_button.configure(state="normal")
            self.execute_button.configure(state="normal")
            set_text(self.validation_text, "データを読み込みました。次に列の対応づけと解析前チェックを行ってください。\n\n元ファイルは変更せず、ファイル参照・ハッシュ・列名だけをプロジェクトへ保存しました。")
        except Exception as exc:
            messagebox.showerror("読み込めませんでした", str(exc), parent=self)

    def map_columns(self) -> None:
        if self.data is None or self.data_file is None:
            return
        specs = self.project["required_variables"]
        if not specs:
            messagebox.showwarning("必要変数が未設定です", "研究設計モードの解析計画で、必要なデータ項目を先に登録してください。", parent=self)
            return
        dialog = MappingDialog(self, specs, [str(column) for column in self.data.columns])
        self.wait_window(dialog)
        if dialog.result is not None:
            self.mapping = dialog.result
            self.service.save_mapping(self.project_id, self.data_file["id"], self.mapping)
            messagebox.showinfo("保存しました", f"{len(self.mapping)}項目の対応を保存しました。", parent=self)

    def validate_data(self) -> None:
        if self.data is None or self.data_file is None:
            return
        try:
            self.validation = self.validator.validate(self.data, self.project["required_variables"], self.mapping)
            self.service.save_validation(self.project_id, self.data_file["id"], self.validation)
            set_text(self.validation_text, pretty(self.validation))
            if self.validation["error_count"]:
                messagebox.showwarning("解析計画との不一致", self.validation["decision"], parent=self)
        except Exception as exc:
            messagebox.showerror("確認できませんでした", str(exc), parent=self)

    def update_analysis_labels(self) -> None:
        method = self.method_label_to_key[self.analysis_method.get()]
        labels = {
            "descriptive": ("要約する変数（空欄なら全列）", "（使用しません）", "追加変数（カンマ区切り）"),
            "missing": ("集計する変数（空欄なら全列）", "（使用しません）", "追加変数（カンマ区切り）"),
            "normality": ("確認する連続変数", "（使用しません）", "（使用しません）"),
            "two_group_continuous": ("連続評価項目", "2値の群変数", "（使用しません）"),
            "paired_continuous": ("測定1（例：介入前）", "測定2（例：介入後）", "（使用しません）"),
            "categorical": ("カテゴリ評価項目", "群変数", "（使用しません）"),
            "multi_group": ("連続評価項目", "3値以上の群変数", "（使用しません）"),
            "correlation": ("変数X", "変数Y", "（使用しません）"),
            "linear_regression": ("連続目的変数", "（使用しません）", "説明変数（数値列、カンマ区切り）"),
            "logistic_regression": ("0/1の目的変数", "（使用しません）", "説明変数（数値列、カンマ区切り）"),
            "kaplan_meier": ("追跡時間", "事象0/1", "群変数（任意）"),
            "cox": ("追跡時間", "事象0/1", "説明変数（数値列、カンマ区切り）"),
            "baseline_table": ("群変数", "（使用しません）", "背景変数（カンマ区切り）"),
        }[method]
        self.outcome_label.configure(text=labels[0])
        self.second_label.configure(text=labels[1])
        self.extra_label.configure(text=labels[2])

    def _params(self, method: str) -> dict[str, Any]:
        outcome, second = self.outcome.get(), self.second.get()
        extra = [value.strip() for value in self.extra.get().split(",") if value.strip()]
        if method in {"descriptive", "missing"}:
            variables = ([outcome] if outcome else []) + extra
            return {"variables": variables}
        if not outcome:
            raise ValueError("最初の変数を選択してください。")
        if method == "normality":
            return {"outcome": outcome}
        if method in {"two_group_continuous", "categorical", "multi_group"}:
            if not second:
                raise ValueError("群変数を選択してください。")
            return {"outcome": outcome, "group": second}
        if method in {"paired_continuous", "correlation"}:
            if not second:
                raise ValueError("2つ目の変数を選択してください。")
            return {"outcome": outcome, "second": second}
        if method in {"linear_regression", "logistic_regression"}:
            return {"outcome": outcome, "predictors": extra}
        if method == "kaplan_meier":
            if not second:
                raise ValueError("事象0/1の列を選択してください。")
            return {"outcome": outcome, "event": second, "group": extra[0] if extra else None}
        if method == "cox":
            if not second:
                raise ValueError("事象0/1の列を選択してください。")
            return {"outcome": outcome, "event": second, "predictors": extra}
        if method == "baseline_table":
            return {"group": outcome, "variables": extra}
        raise ValueError("解析条件を作成できません。")

    def _method_is_in_plan(self, label: str) -> bool:
        if not self.latest_plan:
            return False
        plan_text = " ".join(str(value) for value in self.latest_plan["plan"].values())
        normalized = label.replace("解析", "").replace("比較", "")
        return label in plan_text or (len(normalized) >= 3 and normalized in plan_text)

    def _verify_file_unchanged(self) -> None:
        assert self.data_file is not None
        path = Path(self.data_file["original_path"])
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != self.data_file["sha256"]:
            raise ValueError("読込後に元データファイルが変更されました。安全のため、ファイルを選び直してください。")

    def run_analysis(self) -> None:
        if self.data is None or self.data_file is None:
            messagebox.showwarning("データが必要です", "先にデータを読み込んでください。", parent=self)
            return
        try:
            self._verify_file_unchanged()
            if self.validation is None:
                if not messagebox.askyesno("解析前チェック未実施", "列対応と解析前チェックがまだです。計画との不一致を見落とす可能性があります。続けますか？", icon="warning", parent=self):
                    return
            elif self.validation["error_count"]:
                if not messagebox.askyesno("不一致があります", "解析前チェックでエラーがあります。解析方法は変更しません。内容を確認したうえで、それでも実行しますか？", icon="warning", parent=self):
                    return
            method_label = self.analysis_method.get()
            method = self.method_label_to_key[method_label]
            classification = self.classification.get()
            if classification == "計画済み解析" and not self._method_is_in_plan(method_label):
                if messagebox.askyesno(
                    "確定計画に含まれていません",
                    f"この解析は確定済みの解析計画{('Version ' + self.latest_plan['version']) if self.latest_plan else ''}には含まれていません。\n探索的解析として記録して実行しますか？",
                    icon="warning",
                    parent=self,
                ):
                    classification = "探索的解析"
                    self.classification.set(classification)
                else:
                    return
            params = self._params(method)
            result = self.stats.run(method, self.data, params)
            code = self.stats.build_reproducible_code(Path(self.data_file["original_path"]), method, params)
            r_code = self.r_code_generator.build(
                Path(self.data_file["original_path"]),
                method,
                params,
                str(self.data_file["sha256"]),
            )
            graph_paths: list[str] = []
            if method in {"descriptive", "normality"} and self.outcome.get():
                try:
                    graph_path = self.app.paths.results / self.project_id / f"hist_{self.data_file['id'][:8]}_{self.outcome.get()}.png"
                    graph = self.charts.histogram(self.data, self.outcome.get(), graph_path)
                    result["graph"] = graph
                    graph_paths.append(str(graph_path))
                except Exception as graph_exc:
                    result.setdefault("warnings", []).append(f"グラフを作成できませんでした: {graph_exc}")
            run_id = self.service.save_analysis_run(
                self.project_id,
                self.data_file,
                method_label,
                classification,
                params,
                result,
                code,
                graph_paths,
                r_code=r_code,
            )
            display = (
                pretty(result)
                + "\n\n===== RStudio用スタンドアロン完全版コード =====\n"
                + r_code
                + "\n\n===== アプリ内再実行用Pythonコード =====\n"
                + code
                + f"\n\n解析Run ID: {run_id}"
            )
            set_text(self.result_text, display)
            messagebox.showinfo("解析を保存しました", f"統計計算とRStudio用完全版コードをプロジェクトへ保存しました。\nRun ID: {run_id}", parent=self)
        except Exception as exc:
            messagebox.showerror("解析できませんでした", str(exc), parent=self)
