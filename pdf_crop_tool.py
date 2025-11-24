"""
PDF批量截取和拼接工具
支持在第一页框定选区，然后截取每一页的该区域，并拼接成新的PDF
"""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageDraw
import fitz  # PyMuPDF
import io
from pathlib import Path


class PDFCropTool:
    def __init__(self, root):
        self.root = root
        self.root.title("PDF批量截取工具")
        self.root.geometry("1200x800")
        
        # 变量
        self.pdf_path = None
        self.pdf_doc = None
        self.current_page = 0
        self.crop_boxes = {}  # {page_num: [(x0, y0, x1, y1), ...]} 每页多个选区
        self.default_crop_boxes = []  # 默认截取区域列表 [(x0, y0, x1, y1), ...]
        self.canvas_image = None
        self.photo_image = None
        self.selecting = False
        self.start_x = 0
        self.start_y = 0
        self.rect_id = None
        self.scale_factor = 1.0
        self.zoom_level = 1.0  # 缩放级别
        self.edit_mode = False  # 编辑模式
        self.edit_rect_id = None  # 编辑模式下的矩形
        self.current_crop_index = 0  # 当前编辑的选区索引
        
        # 拖拽调整相关
        self.dragging = False
        self.drag_type = None  # 'move', 'top', 'bottom', 'left', 'right', 'tl', 'tr', 'bl', 'br'
        self.drag_start_x = 0
        self.drag_start_y = 0
        self.handle_size = 8  # 控制点大小
        self.handles = {}  # 存储控制点的ID
        self.temp_crop_boxes = []  # 编辑模式下的临时选区列表
        
        self.setup_ui()
        
    def setup_ui(self):
        """设置用户界面"""
        # 顶部工具栏
        toolbar = ttk.Frame(self.root)
        toolbar.pack(side=tk.TOP, fill=tk.X, padx=5, pady=5)
        
        ttk.Button(toolbar, text="打开PDF", command=self.open_pdf).pack(side=tk.LEFT, padx=2)
        ttk.Label(toolbar, text="页码:").pack(side=tk.LEFT, padx=(10, 2))
        
        self.page_var = tk.StringVar(value="1")
        self.page_entry = ttk.Entry(toolbar, textvariable=self.page_var, width=8)
        self.page_entry.pack(side=tk.LEFT, padx=2)
        self.page_entry.bind('<Return>', lambda e: self.go_to_page())
        
        self.page_label = ttk.Label(toolbar, text="/ 0")
        self.page_label.pack(side=tk.LEFT, padx=2)
        
        ttk.Button(toolbar, text="上一页", command=self.prev_page).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="下一页", command=self.next_page).pack(side=tk.LEFT, padx=2)
        
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10)
        
        ttk.Label(toolbar, text="缩放:").pack(side=tk.LEFT, padx=(10, 2))
        ttk.Button(toolbar, text="-", command=self.zoom_out, width=3).pack(side=tk.LEFT, padx=2)
        self.zoom_label = ttk.Label(toolbar, text="100%", width=6)
        self.zoom_label.pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="+", command=self.zoom_in, width=3).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="重置", command=self.zoom_reset, width=6).pack(side=tk.LEFT, padx=2)
        
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10)
        
        ttk.Button(toolbar, text="设置默认区域", command=self.set_default_crop).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="添加默认区域", command=self.add_default_crop).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="清除当前选区", command=self.clear_selection).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="清除所有默认区域", command=self.clear_all_default).pack(side=tk.LEFT, padx=2)
        
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10)
        
        self.edit_mode_label = ttk.Label(toolbar, text="", foreground="red", font=("Arial", 10, "bold"))
        self.edit_mode_label.pack(side=tk.LEFT, padx=5)
        
        # 主要内容区域
        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 左侧：PDF预览画布
        left_frame = ttk.LabelFrame(main_frame, text="PDF预览（鼠标拖动框选区域）")
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 5))
        
        # 添加滚动条
        canvas_frame = ttk.Frame(left_frame)
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        v_scrollbar = ttk.Scrollbar(canvas_frame, orient=tk.VERTICAL)
        v_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        h_scrollbar = ttk.Scrollbar(canvas_frame, orient=tk.HORIZONTAL)
        h_scrollbar.pack(side=tk.BOTTOM, fill=tk.X)
        
        self.canvas = tk.Canvas(canvas_frame, bg="gray", 
                               yscrollcommand=v_scrollbar.set,
                               xscrollcommand=h_scrollbar.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        v_scrollbar.config(command=self.canvas.yview)
        h_scrollbar.config(command=self.canvas.xview)
        
        # 绑定鼠标事件
        self.canvas.bind("<ButtonPress-1>", self.on_mouse_down)
        self.canvas.bind("<B1-Motion>", self.on_mouse_move)
        self.canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
        
        # 绑定键盘事件
        self.canvas.bind("<space>", self.toggle_edit_mode)
        self.canvas.bind("<Up>", self.scroll_up)
        self.canvas.bind("<Down>", self.scroll_down)
        self.canvas.bind("<Left>", self.prev_page_key)
        self.canvas.bind("<Right>", self.next_page_key)
        self.canvas.bind("<Tab>", self.switch_crop_box)
        self.canvas.bind("<Return>", self.apply_edit_to_current)
        self.canvas.bind("<Escape>", self.exit_edit_mode)
        self.canvas.bind("<Delete>", self.delete_current_crop)
        
        # 绑定鼠标滚轮
        self.canvas.bind("<MouseWheel>", self.on_mousewheel)
        self.canvas.bind("<Button-4>", self.on_mousewheel)  # Linux
        self.canvas.bind("<Button-5>", self.on_mousewheel)  # Linux
        
        # 绑定鼠标移动事件（用于显示光标）
        self.canvas.bind("<Motion>", self.on_motion)
        
        # 让canvas能够获得焦点以接收键盘事件
        self.canvas.focus_set()
        
        # 右侧：控制面板
        right_frame = ttk.Frame(main_frame, width=300)
        right_frame.pack(side=tk.RIGHT, fill=tk.Y)
        right_frame.pack_propagate(False)
        
        # 截取区域信息
        info_frame = ttk.LabelFrame(right_frame, text="截取区域信息")
        info_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(info_frame, text="默认区域:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=2)
        self.default_crop_label = ttk.Label(info_frame, text="未设置 (0个)", foreground="red")
        self.default_crop_label.grid(row=0, column=1, sticky=tk.W, padx=5, pady=2)
        
        ttk.Label(info_frame, text="当前页区域:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=2)
        self.current_crop_label = ttk.Label(info_frame, text="未设置 (0个)")
        self.current_crop_label.grid(row=1, column=1, sticky=tk.W, padx=5, pady=2)
        
        ttk.Label(info_frame, text="编辑中:").grid(row=2, column=0, sticky=tk.W, padx=5, pady=2)
        self.editing_crop_label = ttk.Label(info_frame, text="-", foreground="blue")
        self.editing_crop_label.grid(row=2, column=1, sticky=tk.W, padx=5, pady=2)
        
        # 特殊页面设置
        special_frame = ttk.LabelFrame(right_frame, text="特殊页面区域")
        special_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 列表显示特殊页面
        list_frame = ttk.Frame(special_frame)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.special_pages_list = tk.Listbox(list_frame, yscrollcommand=scrollbar.set)
        self.special_pages_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.special_pages_list.yview)
        
        btn_frame = ttk.Frame(special_frame)
        btn_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Button(btn_frame, text="删除选中", command=self.remove_special_page).pack(fill=tk.X, pady=2)
        ttk.Button(btn_frame, text="跳转到选中", command=self.goto_special_page).pack(fill=tk.X, pady=2)
        
        # 生成设置
        gen_frame = ttk.LabelFrame(right_frame, text="生成设置")
        gen_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(gen_frame, text="垂直间距(px):").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.spacing_var = tk.StringVar(value="10")
        ttk.Entry(gen_frame, textvariable=self.spacing_var, width=10).grid(row=0, column=1, sticky=tk.W, padx=5, pady=5)
        
        ttk.Label(gen_frame, text="页面范围:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.page_range_var = tk.StringVar(value="all")
        ttk.Entry(gen_frame, textvariable=self.page_range_var, width=15).grid(row=1, column=1, sticky=tk.W, padx=5, pady=5)
        ttk.Label(gen_frame, text="(如: 1-10,15,20-25)").grid(row=2, column=0, columnspan=2, sticky=tk.W, padx=5)
        
        ttk.Label(gen_frame, text="纸张大小:").grid(row=3, column=0, sticky=tk.W, padx=5, pady=5)
        self.paper_size_var = tk.StringVar(value="自适应")
        paper_sizes = ["自适应", "A4", "A3", "A5", "Letter", "Legal"]
        paper_combo = ttk.Combobox(gen_frame, textvariable=self.paper_size_var, values=paper_sizes, width=12, state="readonly")
        paper_combo.grid(row=3, column=1, sticky=tk.W, padx=5, pady=5)
        
        ttk.Button(gen_frame, text="预览PDF", command=self.preview_pdf).grid(row=4, column=0, sticky=tk.EW, padx=(5, 2), pady=5)
        ttk.Button(gen_frame, text="生成PDF", command=self.generate_pdf, 
                  style="Accent.TButton").grid(row=4, column=1, sticky=tk.EW, padx=(2, 5), pady=5)
        
        # 状态栏
        self.status_bar = ttk.Label(self.root, text="就绪", relief=tk.SUNKEN)
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        
    def open_pdf(self):
        """打开PDF文件"""
        file_path = filedialog.askopenfilename(
            title="选择PDF文件",
            filetypes=[("PDF文件", "*.pdf"), ("所有文件", "*.*")]
        )
        
        if file_path:
            try:
                if self.pdf_doc:
                    self.pdf_doc.close()
                
                self.pdf_path = file_path
                self.pdf_doc = fitz.open(file_path)
                self.current_page = 0
                self.crop_boxes.clear()
                self.default_crop_box = None
                
                self.page_label.config(text=f"/ {len(self.pdf_doc)}")
                self.page_var.set("1")
                
                self.update_display()
                self.update_crop_info()
                self.update_special_pages_list()
                self.status_bar.config(text=f"已打开: {Path(file_path).name}")
                
            except Exception as e:
                messagebox.showerror("错误", f"无法打开PDF文件: {str(e)}")
                
    def render_page(self):
        """渲染当前页面"""
        if not self.pdf_doc:
            return None
            
        page = self.pdf_doc[self.current_page]
        
        # 获取页面尺寸并计算缩放比例
        base_zoom = 2.0  # 提高基础渲染质量
        zoom = base_zoom * self.zoom_level
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)
        
        # 转换为PIL Image
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        
        # 保存实际缩放因子用于坐标转换
        self.scale_factor = zoom / base_zoom
        
        return img
        
    def update_display(self):
        """更新显示"""
        if not self.pdf_doc:
            return
            
        img = self.render_page()
        if not img:
            return
            
        # 在图像上绘制已有的选区
        draw = ImageDraw.Draw(img)
        
        # 绘制默认选区（如果存在且当前页没有特殊选区）
        if self.default_crop_boxes and self.current_page not in self.crop_boxes:
            # 如果在编辑模式且有临时选区，显示临时选区；否则显示默认选区
            boxes_to_draw = self.temp_crop_boxes if (self.edit_mode and self.temp_crop_boxes) else self.default_crop_boxes
            
            for idx, crop_box in enumerate(boxes_to_draw):
                x0, y0, x1, y1 = crop_box
                # 转换坐标到显示坐标
                display_coords = self.pdf_to_display_coords(x0, y0, x1, y1)
                
                # 根据是否为当前编辑的选区设置颜色
                if self.edit_mode and idx == self.current_crop_index:
                    color = "orange"
                    width = 3
                else:
                    color = "blue"
                    width = 2
                draw.rectangle(display_coords, outline=color, width=width)
            
        # 绘制当前页的特殊选区
        if self.current_page in self.crop_boxes:
            regions = self.crop_boxes[self.current_page]
            if isinstance(regions, list):
                for crop_box in regions:
                    x0, y0, x1, y1 = crop_box
                    display_coords = self.pdf_to_display_coords(x0, y0, x1, y1)
                    draw.rectangle(display_coords, outline="red", width=3)
            else:
                # 兼容旧格式
                x0, y0, x1, y1 = regions
                display_coords = self.pdf_to_display_coords(x0, y0, x1, y1)
                draw.rectangle(display_coords, outline="red", width=3)
        
        self.photo_image = ImageTk.PhotoImage(img)
        
        self.canvas.delete("all")
        self.handles.clear()
        self.canvas_image = self.canvas.create_image(0, 0, anchor=tk.NW, image=self.photo_image)
        
        # 如果在编辑模式，绘制控制点（只为当前选区绘制）
        if self.edit_mode and self.temp_crop_boxes and self.current_page not in self.crop_boxes:
            self.draw_handles()
        
        # 更新滚动区域
        self.canvas.config(scrollregion=self.canvas.bbox(tk.ALL))
        
        self.update_crop_info()
        self.canvas.focus_set()  # 确保canvas能接收键盘事件
        
    def pdf_to_display_coords(self, x0, y0, x1, y1):
        """将PDF坐标转换为显示坐标"""
        page = self.pdf_doc[self.current_page]
        page_width = page.rect.width
        page_height = page.rect.height
        
        # 获取渲染后的图像尺寸
        base_zoom = 2.0
        zoom = base_zoom * self.zoom_level
        render_width = page_width * zoom
        render_height = page_height * zoom
        
        # 转换为显示坐标
        dx0 = (x0 / page_width) * render_width
        dy0 = (y0 / page_height) * render_height
        dx1 = (x1 / page_width) * render_width
        dy1 = (y1 / page_height) * render_height
        
        return (dx0, dy0, dx1, dy1)
        
    def display_to_pdf_coords(self, x0, y0, x1, y1):
        """将显示坐标转换为PDF坐标"""
        page = self.pdf_doc[self.current_page]
        page_width = page.rect.width
        page_height = page.rect.height
        
        base_zoom = 2.0
        zoom = base_zoom * self.zoom_level
        render_width = page_width * zoom
        render_height = page_height * zoom
        
        # 转换为PDF坐标
        px0 = (x0 / render_width) * page_width
        py0 = (y0 / render_height) * page_height
        px1 = (x1 / render_width) * page_width
        py1 = (y1 / render_height) * page_height
        
        return (px0, py0, px1, py1)
        
    def on_mouse_down(self, event):
        """鼠标按下"""
        if not self.pdf_doc:
            return
        
        click_x = self.canvas.canvasx(event.x)
        click_y = self.canvas.canvasy(event.y)
        
        # 如果在编辑模式下，检查是否点击了控制点
        if self.edit_mode and self.temp_crop_boxes and self.current_page not in self.crop_boxes:
            drag_type = self.get_drag_type(click_x, click_y)
            if drag_type:
                self.dragging = True
                self.drag_type = drag_type
                self.drag_start_x = click_x
                self.drag_start_y = click_y
                return
        
        self.selecting = True
        self.start_x = click_x
        self.start_y = click_y
        
        if self.rect_id:
            self.canvas.delete(self.rect_id)
            
    def on_mouse_move(self, event):
        """鼠标移动"""
        current_x = self.canvas.canvasx(event.x)
        current_y = self.canvas.canvasy(event.y)
        
        # 如果正在拖拽控制点
        if self.dragging and self.drag_type:
            dx = current_x - self.drag_start_x
            dy = current_y - self.drag_start_y
            
            self.adjust_crop_box(dx, dy)
            
            self.drag_start_x = current_x
            self.drag_start_y = current_y
            self.update_display()
            return
        
        # 如果正在框选
        if self.selecting:
            if self.rect_id:
                self.canvas.delete(self.rect_id)
                
            self.rect_id = self.canvas.create_rectangle(
                self.start_x, self.start_y, current_x, current_y,
                outline="green", width=2, dash=(5, 5)
            )
        
    def on_mouse_up(self, event):
        """鼠标释放"""
        # 如果正在拖拽，结束拖拽
        if self.dragging:
            self.dragging = False
            self.drag_type = None
            self.status_bar.config(text="选区调整完成")
            return
        
        if not self.selecting:
            return
            
        self.selecting = False
        
        end_x = self.canvas.canvasx(event.x)
        end_y = self.canvas.canvasy(event.y)
        
        # 确保坐标顺序正确
        x0 = min(self.start_x, end_x)
        y0 = min(self.start_y, end_y)
        x1 = max(self.start_x, end_x)
        y1 = max(self.start_y, end_y)
        
        # 检查选区大小
        if abs(x1 - x0) < 10 or abs(y1 - y0) < 10:
            if self.rect_id:
                self.canvas.delete(self.rect_id)
                self.rect_id = None
            return
            
        self.status_bar.config(text="已框选区域，请点击'设置默认区域'按钮，或进入编辑模式(空格键)调整后按Enter应用到当前页")
        
    def set_default_crop(self):
        """设置默认截取区域（替换所有区域）"""
        if not self.rect_id:
            messagebox.showwarning("提示", "请先在页面上拖动鼠标框选区域")
            return
            
        coords = self.canvas.coords(self.rect_id)
        if len(coords) == 4:
            x0, y0, x1, y1 = coords
            crop_box = self.display_to_pdf_coords(x0, y0, x1, y1)
            
            # 替换所有默认区域
            self.default_crop_boxes = [crop_box]
            self.current_crop_index = 0
            
            self.canvas.delete(self.rect_id)
            self.rect_id = None
            
            self.update_display()
            messagebox.showinfo("成功", "已设置默认截取区域（共1个），将应用于所有未单独设置的页面")
    
    def add_default_crop(self):
        """添加默认截取区域（添加到列表）"""
        if not self.rect_id:
            messagebox.showwarning("提示", "请先在页面上拖动鼠标框选区域")
            return
            
        coords = self.canvas.coords(self.rect_id)
        if len(coords) == 4:
            x0, y0, x1, y1 = coords
            crop_box = self.display_to_pdf_coords(x0, y0, x1, y1)
            
            # 添加到默认区域列表
            self.default_crop_boxes.append(crop_box)
            self.current_crop_index = len(self.default_crop_boxes) - 1
            
            self.canvas.delete(self.rect_id)
            self.rect_id = None
            
            self.update_display()
            messagebox.showinfo("成功", f"已添加默认截取区域（共{len(self.default_crop_boxes)}个）")
    
    def clear_all_default(self):
        """清除所有默认区域"""
        if not self.default_crop_boxes:
            messagebox.showinfo("提示", "没有默认区域")
            return
        
        if messagebox.askyesno("确认", f"确定要清除所有默认区域（共{len(self.default_crop_boxes)}个）吗？"):
            self.default_crop_boxes.clear()
            self.current_crop_index = 0
            self.temp_crop_boxes.clear()
            self.edit_mode = False
            self.edit_mode_label.config(text="")
            self.update_display()
            messagebox.showinfo("成功", "已清除所有默认区域")
            
    def clear_selection(self):
        """清除当前选区"""
        if self.rect_id:
            self.canvas.delete(self.rect_id)
            self.rect_id = None
            
        if self.current_page in self.crop_boxes:
            del self.crop_boxes[self.current_page]
            self.update_display()
            self.update_special_pages_list()
            self.status_bar.config(text=f"已清除第 {self.current_page + 1} 页的特殊区域")
        else:
            self.status_bar.config(text="当前页没有特殊区域")
            
    def update_crop_info(self):
        """更新截取区域信息"""
        if self.default_crop_boxes:
            self.default_crop_label.config(
                text=f"已设置 ({len(self.default_crop_boxes)}个)",
                foreground="green"
            )
        else:
            self.default_crop_label.config(text="未设置 (0个)", foreground="red")
        
        # 当前页区域信息
        if self.current_page in self.crop_boxes:
            regions = self.crop_boxes[self.current_page]
            if isinstance(regions, list):
                self.current_crop_label.config(
                    text=f"已设置 ({len(regions)}个)",
                    foreground="green"
                )
            else:
                # 兼容旧格式（单个tuple）
                self.current_crop_label.config(text="已设置 (1个)", foreground="green")
        else:
            self.current_crop_label.config(text="未设置 (0个)")
        
        # 编辑模式信息
        if self.edit_mode and self.temp_crop_boxes:
            current_idx = self.current_crop_index
            total = len(self.temp_crop_boxes)
            self.editing_crop_label.config(
                text=f"区域 {current_idx + 1}/{total}",
                foreground="orange"
            )
        else:
            self.editing_crop_label.config(text="-", foreground="blue")
            
    def update_special_pages_list(self):
        """更新特殊页面列表"""
        self.special_pages_list.delete(0, tk.END)
        for page_num in sorted(self.crop_boxes.keys()):
            self.special_pages_list.insert(tk.END, f"第 {page_num + 1} 页")
            
    def remove_special_page(self):
        """删除选中的特殊页面"""
        selection = self.special_pages_list.curselection()
        if not selection:
            return
            
        idx = selection[0]
        page_num = sorted(self.crop_boxes.keys())[idx]
        del self.crop_boxes[page_num]
        
        self.update_special_pages_list()
        if page_num == self.current_page:
            self.update_display()
            
    def goto_special_page(self):
        """跳转到选中的特殊页面"""
        selection = self.special_pages_list.curselection()
        if not selection:
            return
            
        idx = selection[0]
        page_num = sorted(self.crop_boxes.keys())[idx]
        self.current_page = page_num
        self.page_var.set(str(page_num + 1))
        self.update_display()
        
    def prev_page(self):
        """上一页"""
        if not self.pdf_doc or self.current_page <= 0:
            return
            
        self.current_page -= 1
        self.page_var.set(str(self.current_page + 1))
        self.update_display()
        
    def next_page(self):
        """下一页"""
        if not self.pdf_doc or self.current_page >= len(self.pdf_doc) - 1:
            return
            
        self.current_page += 1
        self.page_var.set(str(self.current_page + 1))
        self.update_display()
        
    def go_to_page(self):
        """跳转到指定页"""
        if not self.pdf_doc:
            return
            
        try:
            page_num = int(self.page_var.get()) - 1
            if 0 <= page_num < len(self.pdf_doc):
                self.current_page = page_num
                self.update_display()
            else:
                messagebox.showwarning("提示", f"页码超出范围 (1-{len(self.pdf_doc)})")
                self.page_var.set(str(self.current_page + 1))
        except ValueError:
            messagebox.showwarning("提示", "请输入有效的页码")
            self.page_var.set(str(self.current_page + 1))
    
    def zoom_in(self):
        """放大"""
        if not self.pdf_doc:
            return
        self.zoom_level = min(self.zoom_level * 1.25, 5.0)
        self.zoom_label.config(text=f"{int(self.zoom_level * 100)}%")
        self.update_display()
        
    def zoom_out(self):
        """缩小"""
        if not self.pdf_doc:
            return
        self.zoom_level = max(self.zoom_level / 1.25, 0.25)
        self.zoom_label.config(text=f"{int(self.zoom_level * 100)}%")
        self.update_display()
        
    def zoom_reset(self):
        """重置缩放"""
        if not self.pdf_doc:
            return
        self.zoom_level = 1.0
        self.zoom_label.config(text="100%")
        self.update_display()
    
    def draw_handles(self):
        """绘制控制点（仅为当前选区）"""
        if not self.temp_crop_boxes or self.current_crop_index >= len(self.temp_crop_boxes):
            return
        
        # 获取当前选区
        crop_box = self.temp_crop_boxes[self.current_crop_index]
        x0, y0, x1, y1 = crop_box
        dx0, dy0, dx1, dy1 = self.pdf_to_display_coords(x0, y0, x1, y1)
        
        cx = (dx0 + dx1) / 2
        cy = (dy0 + dy1) / 2
        hs = self.handle_size
        
        # 创建控制点 - 四个角
        self.handles['tl'] = self.canvas.create_rectangle(
            dx0 - hs, dy0 - hs, dx0 + hs, dy0 + hs,
            fill="orange", outline="white", width=2)
        self.handles['tr'] = self.canvas.create_rectangle(
            dx1 - hs, dy0 - hs, dx1 + hs, dy0 + hs,
            fill="orange", outline="white", width=2)
        self.handles['bl'] = self.canvas.create_rectangle(
            dx0 - hs, dy1 - hs, dx0 + hs, dy1 + hs,
            fill="orange", outline="white", width=2)
        self.handles['br'] = self.canvas.create_rectangle(
            dx1 - hs, dy1 - hs, dx1 + hs, dy1 + hs,
            fill="orange", outline="white", width=2)
        
        # 创建控制点 - 四条边中点
        self.handles['top'] = self.canvas.create_rectangle(
            cx - hs, dy0 - hs, cx + hs, dy0 + hs,
            fill="orange", outline="white", width=2)
        self.handles['bottom'] = self.canvas.create_rectangle(
            cx - hs, dy1 - hs, cx + hs, dy1 + hs,
            fill="orange", outline="white", width=2)
        self.handles['left'] = self.canvas.create_rectangle(
            dx0 - hs, cy - hs, dx0 + hs, cy + hs,
            fill="orange", outline="white", width=2)
        self.handles['right'] = self.canvas.create_rectangle(
            dx1 - hs, cy - hs, dx1 + hs, cy + hs,
            fill="orange", outline="white", width=2)
    
    def get_drag_type(self, x, y):
        """判断点击位置对应的拖拽类型"""
        if not self.temp_crop_boxes or self.current_crop_index >= len(self.temp_crop_boxes):
            return None
        
        # 获取当前选区
        crop_box = self.temp_crop_boxes[self.current_crop_index]
        x0, y0, x1, y1 = crop_box
        dx0, dy0, dx1, dy1 = self.pdf_to_display_coords(x0, y0, x1, y1)
        
        cx = (dx0 + dx1) / 2
        cy = (dy0 + dy1) / 2
        threshold = self.handle_size + 5
        
        # 检查四个角
        if abs(x - dx0) < threshold and abs(y - dy0) < threshold:
            return 'tl'
        if abs(x - dx1) < threshold and abs(y - dy0) < threshold:
            return 'tr'
        if abs(x - dx0) < threshold and abs(y - dy1) < threshold:
            return 'bl'
        if abs(x - dx1) < threshold and abs(y - dy1) < threshold:
            return 'br'
        
        # 检查四条边
        if abs(x - cx) < threshold and abs(y - dy0) < threshold:
            return 'top'
        if abs(x - cx) < threshold and abs(y - dy1) < threshold:
            return 'bottom'
        if abs(x - dx0) < threshold and abs(y - cy) < threshold:
            return 'left'
        if abs(x - dx1) < threshold and abs(y - cy) < threshold:
            return 'right'
        
        # 检查是否在选区内（用于移动）
        if dx0 < x < dx1 and dy0 < y < dy1:
            return 'move'
        
        return None
    
    def adjust_crop_box(self, dx, dy):
        """根据拖拽调整选区"""
        if not self.temp_crop_boxes or self.current_crop_index >= len(self.temp_crop_boxes) or not self.drag_type:
            return
        
        page = self.pdf_doc[self.current_page]
        page_width = page.rect.width
        page_height = page.rect.height
        
        # 获取当前选区
        crop_box = self.temp_crop_boxes[self.current_crop_index]
        x0, y0, x1, y1 = crop_box
        
        # 转换屏幕坐标差值为PDF坐标差值
        base_zoom = 2.0
        zoom = base_zoom * self.zoom_level
        pdf_dx = dx / zoom
        pdf_dy = dy / zoom
        
        # 根据拖拽类型调整
        if self.drag_type == 'move':
            x0 += pdf_dx
            x1 += pdf_dx
            y0 += pdf_dy
            y1 += pdf_dy
            # 边界检查
            if x0 < 0:
                x1 -= x0
                x0 = 0
            if x1 > page_width:
                x0 -= (x1 - page_width)
                x1 = page_width
            if y0 < 0:
                y1 -= y0
                y0 = 0
            if y1 > page_height:
                y0 -= (y1 - page_height)
                y1 = page_height
        
        elif self.drag_type == 'tl':
            x0 += pdf_dx
            y0 += pdf_dy
        elif self.drag_type == 'tr':
            x1 += pdf_dx
            y0 += pdf_dy
        elif self.drag_type == 'bl':
            x0 += pdf_dx
            y1 += pdf_dy
        elif self.drag_type == 'br':
            x1 += pdf_dx
            y1 += pdf_dy
        elif self.drag_type == 'top':
            y0 += pdf_dy
        elif self.drag_type == 'bottom':
            y1 += pdf_dy
        elif self.drag_type == 'left':
            x0 += pdf_dx
        elif self.drag_type == 'right':
            x1 += pdf_dx
        
        # 确保最小尺寸和边界
        min_size = 20
        x0 = max(0, min(x0, x1 - min_size))
        y0 = max(0, min(y0, y1 - min_size))
        x1 = min(page_width, max(x1, x0 + min_size))
        y1 = min(page_height, max(y1, y0 + min_size))
        
        # 更新当前选区
        self.temp_crop_boxes[self.current_crop_index] = (x0, y0, x1, y1)
    
    def on_motion(self, event):
        """鼠标移动时改变光标"""
        if not self.edit_mode or not self.temp_crop_boxes or self.current_page in self.crop_boxes:
            self.canvas.config(cursor="")
            return
        
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        drag_type = self.get_drag_type(x, y)
        
        # 根据拖拽类型设置光标
        cursor_map = {
            'tl': 'top_left_corner',
            'tr': 'top_right_corner',
            'bl': 'bottom_left_corner',
            'br': 'bottom_right_corner',
            'top': 'top_side',
            'bottom': 'bottom_side',
            'left': 'left_side',
            'right': 'right_side',
            'move': 'fleur'
        }
        
        if drag_type in cursor_map:
            self.canvas.config(cursor=cursor_map[drag_type])
        else:
            self.canvas.config(cursor="")
    
    def toggle_edit_mode(self, event):
        """切换编辑模式"""
        if not self.default_crop_boxes:
            self.status_bar.config(text="请先设置默认区域")
            return
        
        self.edit_mode = not self.edit_mode
        
        if self.edit_mode:
            # 进入编辑模式时，复制默认选区列表到临时选区列表
            self.temp_crop_boxes = [box for box in self.default_crop_boxes]
            self.current_crop_index = 0
            self.edit_mode_label.config(text="✏️ 编辑模式 | Tab切换选区 | 拖动控制点调整 | Enter应用 Esc退出")
            self.status_bar.config(text=f"编辑模式：当前区域 1/{len(self.temp_crop_boxes)}，Tab切换，拖动控制点调整，Enter应用，Esc退出")
        else:
            # 退出编辑模式时，清除临时选区（不保存修改）
            self.temp_crop_boxes.clear()
            self.current_crop_index = 0
            self.edit_mode_label.config(text="")
            self.status_bar.config(text="已退出编辑模式")
        
        self.update_display()
        return "break"  # 阻止事件继续传播
    
    def exit_edit_mode(self, event):
        """退出编辑模式"""
        if self.edit_mode:
            self.edit_mode = False
            self.temp_crop_boxes.clear()
            self.current_crop_index = 0
            self.edit_mode_label.config(text="")
            self.status_bar.config(text="已退出编辑模式（未保存修改）")
            self.update_display()
        return "break"
    
    def switch_crop_box(self, event):
        """切换选区（Tab键）"""
        if not self.edit_mode or not self.temp_crop_boxes:
            return "break"
        
        # 切换到下一个选区
        self.current_crop_index = (self.current_crop_index + 1) % len(self.temp_crop_boxes)
        self.status_bar.config(text=f"切换到区域 {self.current_crop_index + 1}/{len(self.temp_crop_boxes)}")
        self.update_display()
        return "break"
    
    def delete_current_crop(self, event):
        """删除当前编辑的选区（Delete键）"""
        if not self.edit_mode or not self.temp_crop_boxes:
            return "break"
        
        if len(self.temp_crop_boxes) == 1:
            messagebox.showwarning("提示", "至少需要保留一个选区")
            return "break"
        
        # 删除当前选区
        del self.temp_crop_boxes[self.current_crop_index]
        
        # 调整当前索引
        if self.current_crop_index >= len(self.temp_crop_boxes):
            self.current_crop_index = len(self.temp_crop_boxes) - 1
        
        self.status_bar.config(text=f"已删除选区，剩余 {len(self.temp_crop_boxes)} 个")
        self.update_display()
        return "break"
    
    def scroll_up(self, event):
        """向上滚动页面"""
        if not self.pdf_doc:
            return "break"
        self.canvas.yview_scroll(-1, "units")
        return "break"
    
    def scroll_down(self, event):
        """向下滚动页面"""
        if not self.pdf_doc:
            return "break"
        self.canvas.yview_scroll(1, "units")
        return "break"
    
    def prev_page_key(self, event):
        """左键：上一页"""
        self.prev_page()
        return "break"
    
    def next_page_key(self, event):
        """右键：下一页"""
        self.next_page()
        return "break"
    
    def on_mousewheel(self, event):
        """鼠标滚轮滚动页面"""
        if not self.pdf_doc:
            return
        
        # Windows和MacOS
        if event.num == 4 or event.delta > 0:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5 or event.delta < 0:
            self.canvas.yview_scroll(1, "units")
    
    def apply_edit_to_current(self, event):
        """编辑模式：应用到当前页"""
        if not self.edit_mode or not self.temp_crop_boxes:
            return
        
        # 保存到当前页的特殊选区列表
        self.crop_boxes[self.current_page] = [box for box in self.temp_crop_boxes]
        self.edit_mode = False
        self.temp_crop_boxes.clear()
        self.current_crop_index = 0
        self.edit_mode_label.config(text="")
        self.update_display()
        self.update_special_pages_list()
        self.status_bar.config(text=f"已将编辑后的区域（共{len(self.crop_boxes[self.current_page])}个）应用到第 {self.current_page + 1} 页")
        return "break"
    
    def parse_page_range(self, range_str):
        """解析页面范围"""
        if not self.pdf_doc:
            return []
            
        total_pages = len(self.pdf_doc)
        pages = set()
        
        if range_str.strip().lower() == "all":
            return list(range(total_pages))
            
        try:
            parts = range_str.split(',')
            for part in parts:
                part = part.strip()
                if '-' in part:
                    start, end = part.split('-')
                    start = int(start.strip()) - 1
                    end = int(end.strip())
                    pages.update(range(max(0, start), min(end, total_pages)))
                else:
                    page = int(part) - 1
                    if 0 <= page < total_pages:
                        pages.add(page)
                        
            return sorted(list(pages))
        except:
            messagebox.showerror("错误", "页面范围格式错误")
            return []
            
    def get_paper_size_pixels(self, paper_size, dpi=300):
        """获取纸张大小的像素尺寸"""
        # 纸张尺寸（单位：毫米）
        paper_sizes_mm = {
            "A4": (210, 297),
            "A3": (297, 420),
            "A5": (148, 210),
            "Letter": (215.9, 279.4),
            "Legal": (215.9, 355.6)
        }
        
        if paper_size not in paper_sizes_mm:
            return None
        
        width_mm, height_mm = paper_sizes_mm[paper_size]
        # 转换为像素 (1英寸 = 25.4毫米)
        width_px = int(width_mm / 25.4 * dpi)
        height_px = int(height_mm / 25.4 * dpi)
        
        return (width_px, height_px)
    
    def collect_cropped_images(self):
        """收集所有截取的图像"""
        # 解析页面范围
        pages_to_process = self.parse_page_range(self.page_range_var.get())
        if not pages_to_process:
            return None
        
        cropped_images = []
        
        for page_num in pages_to_process:
            page = self.pdf_doc[page_num]
            
            # 确定使用哪个截取区域列表
            if page_num in self.crop_boxes:
                crop_boxes_list = self.crop_boxes[page_num]
                # 兼容旧格式（单个tuple）
                if not isinstance(crop_boxes_list, list):
                    crop_boxes_list = [crop_boxes_list]
            else:
                crop_boxes_list = self.default_crop_boxes if self.default_crop_boxes else []
            
            # 截取该页的所有区域
            for crop_box in crop_boxes_list:
                x0, y0, x1, y1 = crop_box
                
                # 创建裁剪矩形
                rect = fitz.Rect(x0, y0, x1, y1)
                
                # 高质量渲染
                zoom = 2.0  # 提高输出质量
                mat = fitz.Matrix(zoom, zoom)
                pix = page.get_pixmap(matrix=mat, clip=rect)
                
                # 转换为PIL Image
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                cropped_images.append(img)
        
        return cropped_images
    
    def paginate_images(self, images, page_width, page_height, spacing, margin=20, autoadapt: bool=False):
        """根据纸张尺寸和间距把多张图片分页（垂直堆叠）
        Parameters:
            images: list[PIL Image]，待分页的图片
            page_width: int，纸张宽度（像素）
            page_height: int，纸张高度（像素）
            spacing: int，图片间距（像素）
            margin: int, default=20，页边距（像素）
            autoadapt: bool, default=False，是否自适应宽度缩放，

        返回一个 PIL Image 列表，每个元素是一页。
        """
        pages = []
        if not images:
            return pages

        # 每页可用区域
        avail_w = page_width - margin * 2
        avail_h = page_height - margin * 2

        current_canvas = Image.new('RGB', (page_width, page_height), 'white')
        current_y = margin

        for img in images:
            # 如果图片宽度超出可用宽度，等比例缩放
            if img.width > avail_w:
                scale = avail_w / img.width
                new_w = int(img.width * scale)
                new_h = int(img.height * scale)
                img_to_place = img.resize((new_w, new_h), Image.LANCZOS)
            elif autoadapt and img.width < avail_w:
                # 自适应模式下，宽度小于可用宽度时放大
                scale = avail_w / img.width
                new_w = int(img.width * scale)
                new_h = int(img.height * scale)
                img_to_place = img.resize((new_w, new_h), Image.LANCZOS)
            else:
                img_to_place = img

            iw, ih = img_to_place.width, img_to_place.height

            # 如果单张图片高度超出可用高度，则缩小以适应单页
            if ih > avail_h:
                scale = avail_h / ih
                iw = int(iw * scale)
                ih = int(ih * scale)
                img_to_place = img_to_place.resize((iw, ih), Image.LANCZOS)

            # 如果当前页剩余空间不足，先保存当前页并新建页
            if current_y + ih > margin + avail_h:
                pages.append(current_canvas)
                current_canvas = Image.new('RGB', (page_width, page_height), 'white')
                current_y = margin

            # 居中放置在可用宽度内
            x = margin + (avail_w - iw) // 2
            current_canvas.paste(img_to_place, (x, current_y))
            current_y += ih + spacing

        # 保存最后一页
        pages.append(current_canvas)
        return pages

    def preview_pdf(self):
        """预览PDF效果"""
        if not self.pdf_doc:
            messagebox.showwarning("提示", "请先打开PDF文件")
            return
            
        if not self.default_crop_boxes:
            messagebox.showwarning("提示", "请先设置默认截取区域")
            return
        
        try:
            spacing = int(self.spacing_var.get())
        except ValueError:
            messagebox.showerror("错误", "间距必须是数字")
            return
        
        self.status_bar.config(text="正在生成预览...")
        self.root.update()
        
        try:
            # 收集截取的图像
            cropped_images = self.collect_cropped_images()
            if not cropped_images:
                messagebox.showwarning("提示", "没有可处理的页面")
                return
            
            # 获取纸张大小设置
            paper_size = self.paper_size_var.get()
            
            if paper_size == "自适应":
                # 自适应模式：使用截取内容的最大宽度作为页面宽度，自动计算高度分页
                if cropped_images:
                    max_width = max(img.width for img in cropped_images)
                    # 使用较大的默认高度（如A4纵向高度）来分页
                    auto_height = int(297 / 25.4 * 150)  # A4高度，150 DPI预览
                    preview_images = self.paginate_images(cropped_images, max_width, auto_height, spacing, margin=20)
                else:
                    preview_images = cropped_images
            else:
                # 指定纸张大小：按纸张尺寸和间距在每页上放多个截取内容（垂直堆叠）
                paper_dims = self.get_paper_size_pixels(paper_size, dpi=150)  # 预览用低分辨率
                if paper_dims:
                    page_width, page_height = paper_dims
                    preview_images = self.paginate_images(cropped_images, page_width, page_height, spacing, margin=20, autoadapt=True)
                else:
                    preview_images = cropped_images
            
            # 创建预览窗口
            self.show_preview_window(preview_images, paper_size)
            self.status_bar.config(text="预览已生成")
            
        except Exception as e:
            messagebox.showerror("错误", f"生成预览时出错: {str(e)}")
            self.status_bar.config(text="预览失败")
    
    def show_preview_window(self, images, paper_size):
        """显示预览窗口"""
        preview_win = tk.Toplevel(self.root)
        preview_win.title(f"PDF预览 - {len(images)}页 - 纸张: {paper_size}")
        preview_win.geometry("800x600")
        
        # 创建工具栏
        toolbar = ttk.Frame(preview_win)
        toolbar.pack(side=tk.TOP, fill=tk.X, padx=5, pady=5)
        
        page_label = ttk.Label(toolbar, text=f"第 1 / {len(images)} 页")
        page_label.pack(side=tk.LEFT, padx=5)
        
        current_page = [0]  # 使用列表以便在内部函数中修改
        
        def show_page(page_idx):
            if 0 <= page_idx < len(images):
                current_page[0] = page_idx
                img = images[page_idx]
                
                # 缩放以适应预览窗口
                canvas_width = canvas.winfo_width()
                canvas_height = canvas.winfo_height()
                
                if canvas_width > 1 and canvas_height > 1:
                    scale_x = (canvas_width - 20) / img.width
                    scale_y = (canvas_height - 20) / img.height
                    scale = min(scale_x, scale_y, 1.0)
                    
                    new_width = int(img.width * scale)
                    new_height = int(img.height * scale)
                    display_img = img.resize((new_width, new_height), Image.LANCZOS)
                else:
                    display_img = img
                
                photo = ImageTk.PhotoImage(display_img)
                canvas.delete("all")
                canvas.create_image(canvas_width // 2, canvas_height // 2, anchor=tk.CENTER, image=photo)
                canvas.image = photo  # 保持引用
                
                page_label.config(text=f"第 {page_idx + 1} / {len(images)} 页")
        
        def prev_page():
            if current_page[0] > 0:
                show_page(current_page[0] - 1)
        
        def next_page():
            if current_page[0] < len(images) - 1:
                show_page(current_page[0] + 1)
        
        ttk.Button(toolbar, text="上一页", command=prev_page).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="下一页", command=next_page).pack(side=tk.LEFT, padx=2)
        
        ttk.Button(toolbar, text="关闭", command=preview_win.destroy).pack(side=tk.RIGHT, padx=2)
        
        # 创建画布
        canvas = tk.Canvas(preview_win, bg="gray")
        canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 绑定键盘事件
        preview_win.bind("<Left>", lambda e: prev_page())
        preview_win.bind("<Right>", lambda e: next_page())
        preview_win.bind("<Escape>", lambda e: preview_win.destroy())
        
        # 延迟显示第一页
        preview_win.after(100, lambda: show_page(0))
    
    def generate_pdf(self):
        """生成新的PDF"""
        if not self.pdf_doc:
            messagebox.showwarning("提示", "请先打开PDF文件")
            return
            
        if not self.default_crop_boxes:
            messagebox.showwarning("提示", "请先设置默认截取区域")
            return
            
        try:
            spacing = int(self.spacing_var.get())
        except ValueError:
            messagebox.showerror("错误", "间距必须是数字")
            return
        
        # 选择保存路径
        save_path = filedialog.asksaveasfilename(
            title="保存PDF",
            defaultextension=".pdf",
            filetypes=[("PDF文件", "*.pdf")]
        )
        
        if not save_path:
            return
            
        try:
            self.status_bar.config(text="正在生成PDF...")
            self.root.update()
            
            # 收集所有截取的图像
            cropped_images = self.collect_cropped_images()
            if not cropped_images:
                messagebox.showwarning("提示", "没有可处理的页面")
                return
            
            # 获取纸张大小设置
            paper_size = self.paper_size_var.get()
            
            if paper_size == "自适应":
                # 自适应模式：使用截取内容的最大宽度，按A4高度标准分页
                if cropped_images:
                    max_width = max(img.width for img in cropped_images)
                    # 使用A4纵向高度作为默认分页高度
                    auto_height = int(297 / 25.4 * 300)  # A4高度，300 DPI
                    pdf_pages = self.paginate_images(cropped_images, max_width, auto_height, spacing, margin=20)
                    
                    # 保存多页PDF
                    if len(pdf_pages) == 1:
                        pdf_pages[0].save(save_path, "PDF", resolution=100.0)
                    else:
                        pdf_pages[0].save(save_path, "PDF", resolution=100.0,
                                          save_all=True, append_images=pdf_pages[1:])
                    output_pages_count = len(pdf_pages)
                else:
                    cropped_images[0].save(save_path, "PDF", resolution=100.0)
                    output_pages_count = 1
            else:
                # 指定纸张大小：在每个纸张上按高度和间距放多个截取内容
                paper_dims = self.get_paper_size_pixels(paper_size, dpi=300)
                if paper_dims:
                    page_width, page_height = paper_dims
                    # 先对图片按纸张宽度进行必要缩放（不会超过宽度），然后分页
                    prepared_images = []
                    for img in cropped_images:
                        if img.width > page_width - 40:  # 考虑左右边距
                            scale = (page_width - 40) / img.width
                            nw = int(img.width * scale)
                            nh = int(img.height * scale)
                            prepared_images.append(img.resize((nw, nh), Image.LANCZOS))
                        else:
                            prepared_images.append(img)

                    pdf_pages = self.paginate_images(prepared_images, page_width, page_height, spacing, margin=20, autoadapt=True)

                    # 保存多页PDF
                    if len(pdf_pages) == 1:
                        pdf_pages[0].save(save_path, "PDF", resolution=100.0)
                    else:
                        pdf_pages[0].save(save_path, "PDF", resolution=100.0,
                                          save_all=True, append_images=pdf_pages[1:])
                    output_pages_count = len(pdf_pages)
                else:
                    # 备用方案：按原始图片保存为多页
                    if len(cropped_images) == 1:
                        cropped_images[0].save(save_path, "PDF", resolution=100.0)
                        output_pages_count = 1
                    else:
                        cropped_images[0].save(save_path, "PDF", resolution=100.0,
                                               save_all=True, append_images=cropped_images[1:])
                        output_pages_count = len(cropped_images)
            
            self.status_bar.config(text=f"PDF已生成: {Path(save_path).name}")
            pages_shown = output_pages_count if 'output_pages_count' in locals() else len(cropped_images)
            messagebox.showinfo("成功", f"PDF已成功生成!\n共 {pages_shown} 页\n纸张大小: {paper_size}")
            
        except Exception as e:
            messagebox.showerror("错误", f"生成PDF时出错: {str(e)}")
            self.status_bar.config(text="生成失败")


def main():
    root = tk.Tk()
    app = PDFCropTool(root)
    root.mainloop()


if __name__ == "__main__":
    main()
