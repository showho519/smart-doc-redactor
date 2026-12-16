import streamlit as st
import streamlit.components.v1 as components
import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError
import io
import base64
import os
import tempfile

st.set_page_config(
    page_title="智慧文件與隱私去識別化工作站",
    page_icon="📄",
    layout="wide"
)

# 統一所有影像展示視窗的基準解析度（4:3 黃金比例，確保所有視窗大小完全一致）
VIEW_W = 640
VIEW_H = 440


def fit_to_viewport(img_bgr, view_w=VIEW_W, view_h=VIEW_H, bg_color=(30, 32, 38)):
    """
    將任意長寬比的影像等比例縮放並置中放入固定大小的展示視窗內（Letterbox），
    回傳：(統一視窗大小的展示圖, 有效影像區資訊 (pad_x, pad_y, new_w, new_h))
    注意：此函式僅用於畫面顯示與互動座標映射，不影響實際高畫質輸出與下載。
    """
    h, w = img_bgr.shape[:2]
    scale = min(view_w / float(w), view_h / float(h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    resized = cv2.resize(img_bgr, (new_w, new_h), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    canvas = np.full((view_h, view_w, 3), bg_color, dtype=np.uint8)

    pad_x = (view_w - new_w) // 2
    pad_y = (view_h - new_h) // 2
    canvas[pad_y:pad_y + new_h, pad_x:pad_x + new_w] = resized

    # 畫上細微邊框區隔有效影像範圍
    cv2.rectangle(canvas, (pad_x, pad_y), (pad_x + new_w - 1, pad_y + new_h - 1), (70, 75, 85), 1)
    return canvas, (pad_x, pad_y, new_w, new_h)


# --- 雙向通訊自訂互動元件 ---

@st.cache_resource
def _get_quad_component():
    """功能 1 專用：單一綠色細線四邊形拖曳元件"""
    comp_dir = os.path.join(tempfile.gettempdir(), "st_single_quad_cropper_v4")
    os.makedirs(comp_dir, exist_ok=True)
    index_path = os.path.join(comp_dir, "index.html")
    html_content = """<!DOCTYPE html>
<html>
<head>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 100%; background: transparent; overflow: hidden; user-select: none; }
  canvas { display: block; width: 100%; height: auto; border-radius: 8px; }
</style>
</head>
<body>
<canvas id="c"></canvas>
<script>
  const canvas = document.getElementById("c");
  const ctx = canvas.getContext("2d");

  let W = 640, H = 440;
  let pts = [
    { x: 160, y: 60 },
    { x: 480, y: 60 },
    { x: 480, y: 380 },
    { x: 160, y: 380 }
  ];
  let dragIdx = -1;
  let isDraggingBox = false;
  let initialized = false;
  let lastMouse = { x: 0, y: 0 };
  let loadedSrc = "";
  const HANDLE_R = 7;
  const img = new Image();

  function sendMsg(type, data) {
    window.parent.postMessage(Object.assign({
      isStreamlitMessage: true,
      type: type
    }, data), "*");
  }

  function syncHeight() {
    const h = canvas.getBoundingClientRect().height;
    if (h > 0) sendMsg("streamlit:setFrameHeight", { height: Math.ceil(h) });
  }

  function pushValue() {
    const out = pts.map(p => [
      Number((Math.max(0, Math.min(1, p.x / W))).toFixed(4)),
      Number((Math.max(0, Math.min(1, p.y / H))).toFixed(4))
    ]);
    sendMsg("streamlit:setComponentValue", { value: out, dataType: "json" });
  }

  function pointInPoly(x, y, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const xi = poly[i].x, yi = poly[i].y;
      const xj = poly[j].x, yj = poly[j].y;
      const intersect = ((yi > y) !== (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi + 1e-9) + xi);
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function draw() {
    ctx.clearRect(0, 0, W, H);
    if (img.complete && img.naturalWidth > 0) {
      ctx.drawImage(img, 0, 0, W, H);
    }
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    for (let i = 1; i < 4; i++) ctx.lineTo(pts[i].x, pts[i].y);
    ctx.closePath();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = "#00FF00";
    ctx.stroke();

    for (let i = 0; i < 4; i++) {
      ctx.beginPath();
      ctx.arc(pts[i].x, pts[i].y, HANDLE_R, 0, Math.PI * 2);
      ctx.fillStyle = "#FFFFFF";
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = "#00FF00";
      ctx.stroke();
    }
  }

  function getPos(e) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = W / rect.width;
    const scaleY = H / rect.height;
    const clientX = e.touches ? e.touches[0].clientX : e.clientX;
    const clientY = e.touches ? e.touches[0].clientY : e.clientY;
    return {
      x: (clientX - rect.left) * scaleX,
      y: (clientY - rect.top) * scaleY
    };
  }

  function onDown(e) {
    e.preventDefault();
    const pos = getPos(e);
    lastMouse = pos;
    for (let i = 0; i < 4; i++) {
      if (Math.hypot(pos.x - pts[i].x, pos.y - pts[i].y) <= HANDLE_R + 8) {
        dragIdx = i;
        return;
      }
    }
    if (pointInPoly(pos.x, pos.y, pts)) {
      isDraggingBox = true;
    }
  }

  function onMove(e) {
    const pos = getPos(e);
    if (dragIdx !== -1) {
      pts[dragIdx].x = Math.max(0, Math.min(W, pos.x));
      pts[dragIdx].y = Math.max(0, Math.min(H, pos.y));
      draw();
    } else if (isDraggingBox) {
      const dx = pos.x - lastMouse.x;
      const dy = pos.y - lastMouse.y;
      const minX = Math.min(...pts.map(p => p.x));
      const maxX = Math.max(...pts.map(p => p.x));
      const minY = Math.min(...pts.map(p => p.y));
      const maxY = Math.max(...pts.map(p => p.y));
      const clampedDx = Math.max(-minX, Math.min(W - maxX, dx));
      const clampedDy = Math.max(-minY, Math.min(H - maxY, dy));
      for (let i = 0; i < 4; i++) {
        pts[i].x += clampedDx;
        pts[i].y += clampedDy;
      }
      lastMouse = pos;
      draw();
    } else {
      let overHandle = false;
      for (let i = 0; i < 4; i++) {
        if (Math.hypot(pos.x - pts[i].x, pos.y - pts[i].y) <= HANDLE_R + 8) overHandle = true;
      }
      if (overHandle) canvas.style.cursor = "grab";
      else if (pointInPoly(pos.x, pos.y, pts)) canvas.style.cursor = "move";
      else canvas.style.cursor = "default";
    }
  }

  function onUp() {
    if (dragIdx !== -1 || isDraggingBox) {
      dragIdx = -1;
      isDraggingBox = false;
      pushValue();
    }
  }

  canvas.addEventListener("mousedown", onDown);
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseup", onUp);
  window.addEventListener("resize", syncHeight);

  window.addEventListener("message", (event) => {
    if (event.data && event.data.type === "streamlit:render") {
      const args = event.data.args || {};
      if (args.w && args.h && (canvas.width !== args.w || canvas.height !== args.h)) {
        W = args.w;
        H = args.h;
        canvas.width = W;
        canvas.height = H;
      }
      if (!initialized && Array.isArray(args.norm_pts) && args.norm_pts.length === 4) {
        pts = args.norm_pts.map(p => ({ x: p[0] * W, y: p[1] * H }));
        initialized = true;
      }
      if (args.b64_img && loadedSrc !== args.b64_img) {
        loadedSrc = args.b64_img;
        img.onload = () => {
          draw();
          syncHeight();
        };
        img.src = "data:image/jpeg;base64," + args.b64_img;
      } else {
        draw();
        syncHeight();
      }
    }
  });

  sendMsg("streamlit:componentReady", { apiVersion: 1 });
</script>
</body>
</html>"""
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    return components.declare_component("single_quad_cropper_v4", path=comp_dir)


@st.cache_resource
def _get_circle_component():
    """功能 5 專用：單一紫色圓形修復準星拖曳元件（統一 640x440 視窗）"""
    comp_dir = os.path.join(tempfile.gettempdir(), "st_single_circle_inpaint_v2")
    os.makedirs(comp_dir, exist_ok=True)
    index_path = os.path.join(comp_dir, "index.html")
    html_content = """<!DOCTYPE html>
<html>
<head>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 100%; background: transparent; overflow: hidden; user-select: none; }
  canvas { display: block; width: 100%; height: auto; border-radius: 8px; }
</style>
</head>
<body>
<canvas id="c"></canvas>
<script>
  const canvas = document.getElementById("c");
  const ctx = canvas.getContext("2d");

  let W = 640, H = 440;
  let cx = 420, cy = 360, r = 24;
  let mode = "none";
  let initialized = false;
  let lastMouse = { x: 0, y: 0 };
  let loadedSrc = "";
  const HANDLE_R = 7;
  const img = new Image();

  function sendMsg(type, data) {
    window.parent.postMessage(Object.assign({
      isStreamlitMessage: true,
      type: type
    }, data), "*");
  }

  function syncHeight() {
    const h = canvas.getBoundingClientRect().height;
    if (h > 0) sendMsg("streamlit:setFrameHeight", { height: Math.ceil(h) });
  }

  function pushValue() {
    const out = {
      x: Number((Math.max(0.01, Math.min(0.99, cx / W))).toFixed(4)),
      y: Number((Math.max(0.01, Math.min(0.99, cy / H))).toFixed(4)),
      r: Number((Math.max(0.01, Math.min(0.25, r / W))).toFixed(4))
    };
    sendMsg("streamlit:setComponentValue", { value: out, dataType: "json" });
  }

  function draw() {
    ctx.clearRect(0, 0, W, H);
    if (img.complete && img.naturalWidth > 0) {
      ctx.drawImage(img, 0, 0, W, H);
    }

    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(217, 70, 239, 0.18)";
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = "#E879F9";
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(cx - 6, cy); ctx.lineTo(cx + 6, cy);
    ctx.moveTo(cx, cy - 6); ctx.lineTo(cx, cy + 6);
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#FFFFFF";
    ctx.stroke();

    const hx = cx + r, hy = cy;
    ctx.beginPath();
    ctx.arc(hx, hy, HANDLE_R, 0, Math.PI * 2);
    ctx.fillStyle = "#FFFFFF";
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = "#D946EF";
    ctx.stroke();
  }

  function getPos(e) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = W / rect.width;
    const scaleY = H / rect.height;
    const clientX = e.touches ? e.touches[0].clientX : e.clientX;
    const clientY = e.touches ? e.touches[0].clientY : e.clientY;
    return {
      x: (clientX - rect.left) * scaleX,
      y: (clientY - rect.top) * scaleY
    };
  }

  function onDown(e) {
    e.preventDefault();
    const pos = getPos(e);
    lastMouse = pos;
    const distToHandle = Math.hypot(pos.x - (cx + r), pos.y - cy);
    const distToCenter = Math.hypot(pos.x - cx, pos.y - cy);

    if (distToHandle <= HANDLE_R + 8 || Math.abs(distToCenter - r) <= 8) {
      mode = "resize";
    } else if (distToCenter < r) {
      mode = "move";
    }
  }

  function onMove(e) {
    const pos = getPos(e);
    if (mode === "resize") {
      const newR = Math.hypot(pos.x - cx, pos.y - cy);
      r = Math.max(10, Math.min(W * 0.25, newR));
      draw();
    } else if (mode === "move") {
      const dx = pos.x - lastMouse.x;
      const dy = pos.y - lastMouse.y;
      cx = Math.max(r, Math.min(W - r, cx + dx));
      cy = Math.max(r, Math.min(H - r, cy + dy));
      lastMouse = pos;
      draw();
    } else {
      const distToHandle = Math.hypot(pos.x - (cx + r), pos.y - cy);
      const distToCenter = Math.hypot(pos.x - cx, pos.y - cy);
      if (distToHandle <= HANDLE_R + 8 || Math.abs(distToCenter - r) <= 8) {
        canvas.style.cursor = "ew-resize";
      } else if (distToCenter < r) {
        canvas.style.cursor = "move";
      } else {
        canvas.style.cursor = "default";
      }
    }
  }

  function onUp() {
    if (mode !== "none") {
      mode = "none";
      pushValue();
    }
  }

  canvas.addEventListener("mousedown", onDown);
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseup", onUp);
  window.addEventListener("resize", syncHeight);

  window.addEventListener("message", (event) => {
    if (event.data && event.data.type === "streamlit:render") {
      const args = event.data.args || {};
      if (args.w && args.h && (canvas.width !== args.w || canvas.height !== args.h)) {
        W = args.w;
        H = args.h;
        canvas.width = W;
        canvas.height = H;
      }
      if (!initialized && args.circle_cfg) {
        cx = args.circle_cfg.x * W;
        cy = args.circle_cfg.y * H;
        r = args.circle_cfg.r * W;
        initialized = true;
      }
      if (args.b64_img && loadedSrc !== args.b64_img) {
        loadedSrc = args.b64_img;
        img.onload = () => {
          draw();
          syncHeight();
        };
        img.src = "data:image/jpeg;base64," + args.b64_img;
      } else {
        draw();
        syncHeight();
      }
    }
  });

  sendMsg("streamlit:componentReady", { apiVersion: 1 });
</script>
</body>
</html>"""
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    return components.declare_component("single_circle_inpaint_v2", path=comp_dir)


def interactive_quad_editor(img_bgr, key="quad_editor"):
    """呼叫統一 640x440 視窗的雙向四邊形拖曳元件，並自動還原真實影像座標"""
    h, w = img_bgr.shape[:2]
    view_canvas, (pad_x, pad_y, new_w, new_h) = fit_to_viewport(img_bgr, VIEW_W, VIEW_H)

    _, buf = cv2.imencode(".jpg", view_canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    b64_img = base64.b64encode(buf).decode("utf-8")

    reset_cnt = st.session_state.get("quad_reset_cnt", 0)
    state_key = f"{key}_view_pts_{w}_{h}_{reset_cnt}"
    if state_key not in st.session_state:
        # 預設放在有效影像區正中央
        x0 = (pad_x + new_w * 0.25) / VIEW_W
        x1 = (pad_x + new_w * 0.75) / VIEW_W
        y0 = (pad_y + new_h * 0.14) / VIEW_H
        y1 = (pad_y + new_h * 0.86) / VIEW_H
        st.session_state[state_key] = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]

    quad_comp = _get_quad_component()
    ret = quad_comp(
        w=VIEW_W,
        h=VIEW_H,
        b64_img=b64_img,
        norm_pts=st.session_state[state_key],
        default=st.session_state[state_key],
        key=f"{key}_widget_{w}_{h}_{reset_cnt}"
    )

    if isinstance(ret, list) and len(ret) == 4:
        st.session_state[state_key] = ret

    # 將視窗座標精準反算回原始影像像素座標
    pixel_pts = []
    for p in st.session_state[state_key]:
        vx = p[0] * VIEW_W
        vy = p[1] * VIEW_H
        real_x = np.clip((vx - pad_x) / float(new_w) * w, 0, w - 1)
        real_y = np.clip((vy - pad_y) / float(new_h) * h, 0, h - 1)
        pixel_pts.append([real_x, real_y])
    return np.array(pixel_pts, dtype="float32")


def interactive_circle_editor(img_bgr, key="circle_editor"):
    """呼叫統一 640x440 視窗的雙向圓形修復準星拖曳元件，並自動還原真實影像座標"""
    h, w = img_bgr.shape[:2]
    view_canvas, (pad_x, pad_y, new_w, new_h) = fit_to_viewport(img_bgr, VIEW_W, VIEW_H)

    _, buf = cv2.imencode(".jpg", view_canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    b64_img = base64.b64encode(buf).decode("utf-8")

    reset_cnt = st.session_state.get("circle_reset_cnt", 0)
    state_key = f"{key}_view_cfg_{w}_{h}_{reset_cnt}"
    if state_key not in st.session_state:
        init_x = (pad_x + new_w * 0.81) / VIEW_W
        init_y = (pad_y + new_h * 0.88) / VIEW_H
        init_r = (new_w * 0.065) / VIEW_W
        st.session_state[state_key] = {"x": init_x, "y": init_y, "r": init_r}

    circle_comp = _get_circle_component()
    ret = circle_comp(
        w=VIEW_W,
        h=VIEW_H,
        b64_img=b64_img,
        circle_cfg=st.session_state[state_key],
        default=st.session_state[state_key],
        key=f"{key}_widget_{w}_{h}_{reset_cnt}"
    )

    if isinstance(ret, dict) and "x" in ret and "y" in ret and "r" in ret:
        st.session_state[state_key] = ret

    cfg = st.session_state[state_key]
    vx = cfg["x"] * VIEW_W
    vy = cfg["y"] * VIEW_H
    vr = cfg["r"] * VIEW_W

    real_x_pct = float(np.clip((vx - pad_x) / float(new_w), 0.0, 1.0))
    real_y_pct = float(np.clip((vy - pad_y) / float(new_h), 0.0, 1.0))
    real_r_px = max(5, int(round((vr / float(new_w)) * w)))
    return real_x_pct, real_y_pct, real_r_px


# --- 影像處理核心演算法與防呆驗證函式 ---

def load_and_validate_image(uploaded_file, max_dim=1600, max_mb=30):
    """圖片讀取與防呆驗證：檢查檔案大小、格式損毀、最小解析度並自動縮放過大圖片"""
    if uploaded_file is None:
        return None, None

    file_bytes = uploaded_file.getvalue()
    if len(file_bytes) == 0:
        return None, "❌ 上傳的檔案為空檔案（0 bytes），請重新選擇有效圖片。"
    if len(file_bytes) > max_mb * 1024 * 1024:
        return None, f"❌ 圖片檔案過大（超過 {max_mb} MB），請壓縮後再上傳。"

    try:
        pil_img = Image.open(io.BytesIO(file_bytes))
        pil_img.verify()
        pil_img = Image.open(io.BytesIO(file_bytes)).convert("RGB")
    except UnidentifiedImageError:
        return None, "❌ 無法辨識的圖片格式！請確認上傳的是標準 JPG、PNG 或 WEBP 檔案。"
    except Exception as e:
        return None, f"❌ 圖片檔案已損毀或無法解析：{e}"

    w, h = pil_img.size
    if w < 30 or h < 30:
        return None, f"❌ 圖片解析度過小（{w}x{h} px），至少需要 30x30 px 才能進行影像處理。"

    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        new_w, new_h = int(w * scale), int(h * scale)
        pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        st.toast(f"ℹ️ 偵測到高解析度圖片，已自動最佳化縮放為 {new_w}x{new_h} px 以提升處理速度。")

    img_bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    return img_bgr, None


def generate_sample_image():
    """動態生成一張帶有透視傾斜、陰影、人像區、個資文字、螢光筆與污漬的測試文件圖"""
    img = np.ones((600, 800, 3), dtype=np.uint8) * 55
    doc = np.ones((450, 340, 3), dtype=np.uint8) * 245
    cv2.putText(doc, "CONFIDENTIAL REPORT", (20, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (20, 20, 20), 2)
    cv2.line(doc, (20, 58), (320, 58), (80, 80, 80), 2)

    cv2.rectangle(doc, (22, 75), (112, 180), (210, 220, 230), -1)
    cv2.ellipse(doc, (67, 118), (22, 28), 0, 0, 360, (135, 165, 215), -1)
    cv2.ellipse(doc, (67, 102), (23, 16), 0, 180, 360, (40, 40, 45), -1)
    cv2.circle(doc, (59, 116), 3, (30, 30, 30), -1)
    cv2.circle(doc, (75, 116), 3, (30, 30, 30), -1)
    cv2.ellipse(doc, (67, 175), (34, 24), 0, 180, 360, (120, 90, 60), -1)

    cv2.putText(doc, "ID: A123456789", (125, 102), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2)
    cv2.putText(doc, "TEL: 0912-345-678", (125, 134), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (20, 20, 20), 2)
    cv2.putText(doc, "ACC: 8820-9910-44", (125, 166), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (20, 20, 20), 2)

    cv2.rectangle(doc, (22, 212), (310, 246), (0, 245, 255), -1)
    cv2.putText(doc, "KEY: BUDGET $50,000 USD", (28, 236), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (10, 10, 10), 2)

    for i in range(4):
        y = 280 + i * 32
        cv2.putText(doc, f"Clause {i + 1}: Standard operation terms.", (22, y), cv2.FONT_HERSHEY_SIMPLEX, 0.48,
                    (45, 45, 45), 1)

    cv2.circle(doc, (275, 395), 18, (30, 30, 220), -1)

    src_pts = np.float32([[0, 0], [340, 0], [340, 450], [0, 450]])
    dst_pts = np.float32([[215, 55], [615, 95], [575, 545], [165, 495]])
    M = cv2.getPerspectiveTransform(src_pts, dst_pts)
    warped_doc = cv2.warpPerspective(doc, M, (800, 600))

    mask = np.zeros((600, 800), dtype=np.uint8)
    cv2.fillConvexPoly(mask, dst_pts.astype(np.int32), 255)
    img[mask == 255] = warped_doc[mask == 255]

    shadow = np.ones_like(img, dtype=np.float32)
    for x in range(800):
        shadow[:, x] = 0.55 + 0.45 * (x / 800.0)
    img = np.clip(img * shadow, 0, 255).astype(np.uint8)
    return img


def order_points(pts):
    """將四個頂點依照 [左上, 右上, 右下, 左下] 排序"""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def warp_from_points(img_bgr, pts):
    """根據給定的四個頂點執行透視變換（含退化多邊形與面積過小防呆檢查）"""
    rect = order_points(np.array(pts, dtype="float32"))
    (tl, tr, br, bl) = rect

    area = cv2.contourArea(rect)
    if area < 400:
        return img_bgr.copy(), rect, "⚠️ 選取框面積過小或頂點重疊，已自動維持原圖顯示。"

    widthA = np.linalg.norm(br - bl)
    widthB = np.linalg.norm(tr - tl)
    maxWidth = max(int(widthA), int(widthB), 50)

    heightA = np.linalg.norm(tr - br)
    heightB = np.linalg.norm(tl - bl)
    maxHeight = max(int(heightA), int(heightB), 50)

    if maxWidth > 4000 or maxHeight > 4000:
        return img_bgr.copy(), rect, "⚠️ 透視變換比例異常，請重新調整四個頂點位置。"

    dst = np.array([
        [0, 0],
        [maxWidth - 1, 0],
        [maxWidth - 1, maxHeight - 1],
        [0, maxHeight - 1]
    ], dtype="float32")

    M = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(img_bgr, M, (maxWidth, maxHeight))
    return warped, rect, None


def auto_detect_quad(img_bgr, canny_low, canny_high):
    """自動尋找文件四邊形頂點（含低閾值 >= 高閾值防呆）"""
    if canny_low >= canny_high:
        canny_high = canny_low + 20

    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edged = cv2.Canny(blurred, canny_low, canny_high)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    edged = cv2.morphologyEx(edged, cv2.MORPH_CLOSE, kernel)

    cnts, _ = cv2.findContours(edged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cnts = sorted(cnts, key=cv2.contourArea, reverse=True)[:5]

    for c in cnts:
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4 and cv2.contourArea(c) > (w * h * 0.08):
            return approx.reshape(4, 2), True

    fallback = np.array([
        [w * 0.25, h * 0.14],
        [w * 0.75, h * 0.14],
        [w * 0.75, h * 0.86],
        [w * 0.25, h * 0.86]
    ], dtype="float32")
    return fallback, False


def feature_2_doc_enhance(img_bgr, mode, block_size, c_val, clip_limit):
    """功能 2：文件去陰影與自適應二值化增強"""
    if mode == "CLAHE 均勻補光 (保留色彩)":
        lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=max(0.5, clip_limit), tileGridSize=(8, 8))
        cl = clahe.apply(l)
        merged = cv2.merge((cl, a, b))
        return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)
    else:
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        dilated = cv2.dilate(gray, np.ones((7, 7), np.uint8))
        bg = cv2.medianBlur(dilated, 21)
        diff = 255 - cv2.absdiff(gray, bg)
        norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX)
        block_size = max(3, int(block_size))
        if block_size % 2 == 0:
            block_size += 1
        thresh = cv2.adaptiveThreshold(
            norm, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block_size, c_val
        )
        return cv2.cvtColor(thresh, cv2.COLOR_GRAY2BGR)


def apply_redact_effect(roi, style, strength):
    h, w = roi.shape[:2]
    if h <= 0 or w <= 0:
        return roi
    if style == "馬賽克 (Pixelate)":
        factor = max(2, int(strength))
        small = cv2.resize(roi, (max(1, w // factor), max(1, h // factor)), interpolation=cv2.INTER_LINEAR)
        return cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
    elif style == "高斯模糊 (Blur)":
        k = max(3, int(strength) * 2 + 1)
        return cv2.GaussianBlur(roi, (k, k), 0)
    else:
        return np.zeros_like(roi)


def detect_face_safe(img_bgr):
    h_img, w_img = img_bgr.shape[:2]
    face_boxes = []
    if hasattr(cv2, "CascadeClassifier") and hasattr(cv2, "data"):
        try:
            cascade_path = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
            face_cascade = cv2.CascadeClassifier(cascade_path)
            if not face_cascade.empty():
                gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
                faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(25, 25))
                for (x, y, w, h) in faces:
                    face_boxes.append((x, y, w, h))
        except Exception:
            pass

    if len(face_boxes) == 0:
        ycrcb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2YCrCb)
        skin_mask = cv2.inRange(ycrcb, np.array([0, 133, 77]), np.array([255, 173, 127]))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_OPEN, kernel)
        skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_CLOSE, kernel)
        cnts, _ = cv2.findContours(skin_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            x, y, w, h = cv2.boundingRect(c)
            aspect = w / float(h + 1e-5)
            if 0.55 <= aspect <= 1.45 and 25 < w < w_img * 0.5 and 25 < h < h_img * 0.5:
                pad_x, pad_y = int(w * 0.15), int(h * 0.2)
                nx = max(0, x - pad_x)
                ny = max(0, y - pad_y)
                nw = min(w_img - nx, w + 2 * pad_x)
                nh = min(h_img - ny, h + 2 * pad_y)
                face_boxes.append((nx, ny, nw, nh))
    return face_boxes


def feature_3_privacy_redaction(img_bgr, detect_face, detect_text, redact_style, strength, morph_w):
    """功能 3：人臉與敏感文字/條碼區塊自動偵測與隱私遮蔽"""
    result = img_bgr.copy()
    h_img, w_img = result.shape[:2]
    face_boxes = detect_face_safe(result)
    text_boxes = []

    if detect_text:
        gray = cv2.cvtColor(result, cv2.COLOR_BGR2GRAY)
        grad_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, grad_kernel)
        _, bw = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        connect_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(morph_w)), 3))
        connected = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, connect_kernel)
        cnts, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for c in cnts:
            x, y, w, h = cv2.boundingRect(c)
            aspect = w / float(h + 1e-5)
            if not (2.0 < aspect < 22 and 10 < h < h_img * 0.14 and 35 < w < w_img * 0.85):
                continue

            roi_bw = bw[y:y + h, x:x + w]
            if roi_bw.size == 0:
                continue
            fill_ratio = cv2.countNonZero(roi_bw) / float(w * h)
            mid_row = roi_bw[h // 2, :]
            transitions = np.count_nonzero(np.diff(mid_row > 0))
            if not (0.18 <= fill_ratio <= 0.72 and transitions >= 6):
                continue

            is_portrait_part = False
            cx, cy = x + w / 2.0, y + h / 2.0
            for (fx, fy, fw, fh) in face_boxes:
                if (fx - fw * 0.4 <= cx <= fx + fw * 1.4) and (fy - fh * 0.6 <= cy <= fy + fh * 1.8):
                    is_portrait_part = True
                    break

            if not is_portrait_part:
                text_boxes.append((x, y, w, h))

    final_boxes = []
    if detect_face:
        final_boxes.extend(face_boxes)
    if detect_text:
        final_boxes.extend(text_boxes)

    for (x, y, w, h) in final_boxes:
        x1, y1 = max(0, x), max(0, y)
        x2, y2 = min(w_img, x + w), min(h_img, y + h)
        if x2 > x1 and y2 > y1:
            roi = result[y1:y2, x1:x2]
            result[y1:y2, x1:x2] = apply_redact_effect(roi, redact_style, strength)
            cv2.rectangle(result, (x1, y1), (x2, y2), (0, 0, 255), 2)

    return result, len(final_boxes)


def feature_4_hsv_highlight(img_bgr, target_color, h_tol, s_min, v_min, bg_dim):
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    color_centers = {
        "黃色螢光筆 (Yellow)": 28,
        "粉紅螢光筆 (Pink/Magenta)": 165,
        "綠色螢光筆 (Green)": 60,
        "藍色螢光筆 (Cyan/Blue)": 100
    }
    center = color_centers.get(target_color, 28)
    lower = np.array([max(0, center - h_tol), s_min, v_min])
    upper = np.array([min(179, center + h_tol), 255, 255])

    mask = cv2.inRange(hsv, lower, upper)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    mask = cv2.dilate(mask, kernel, iterations=1)

    gray_bg = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    gray_bg = (gray_bg * bg_dim).astype(np.uint8)
    gray_bgr = cv2.cvtColor(gray_bg, cv2.COLOR_GRAY2BGR)

    result = np.where(mask[:, :, None] == 255, img_bgr, gray_bgr)
    return result, mask


def feature_5_inpainting(img_bgr, x_pct, y_pct, radius_px, method_name):
    h, w = img_bgr.shape[:2]
    cx = int(np.clip(w * x_pct, 0, w - 1))
    cy = int(np.clip(h * y_pct, 0, h - 1))
    safe_r = max(3, min(int(radius_px), min(w, h) // 2))

    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.circle(mask, (cx, cy), safe_r, 255, -1)

    method = cv2.INPAINT_TELEA if "Telea" in method_name else cv2.INPAINT_NS
    return cv2.inpaint(img_bgr, mask, inpaintRadius=7, flags=method)


# --- 主介面佈局 ---

st.title("📄 智慧文件與隱私去識別化工作站")
st.markdown("在左側邊欄勾選並調整五大影像處理功能，右側將即時呈現處理前後對照結果。")

with st.sidebar:
    st.header("1️⃣ 選擇圖片來源")
    img_source = st.radio("輸入方式", ["使用內建測試文件", "上傳本機圖片", "即時攝影機拍照"])

    raw_bgr = None
    if img_source == "使用內建測試文件":
        raw_bgr = generate_sample_image()
    elif img_source == "上傳本機圖片":
        uploaded = st.file_uploader("支援 JPG / PNG / WEBP（上限 30MB）", type=["jpg", "jpeg", "png", "webp"])
        if uploaded is not None:
            raw_bgr, err_msg = load_and_validate_image(uploaded)
            if err_msg:
                st.error(err_msg)
    else:
        cam_img = st.camera_input("拍攝文件照片")
        if cam_img is not None:
            raw_bgr, err_msg = load_and_validate_image(cam_img)
            if err_msg:
                st.error(err_msg)

    st.divider()
    st.header("2️⃣ 影像處理管線設定")

    # 功能 1 設定
    with st.expander("📐 功能 1：文件邊緣偵測與透視校正", expanded=True):
        use_f1 = st.checkbox("✅ 啟用透視校正", value=True)
        auto_f1 = True
        canny_low, canny_high = 50, 150
        if use_f1:
            auto_f1 = st.checkbox("自動尋找文件四邊形輪廓", value=True)
            if auto_f1:
                canny_low = st.slider("Canny 低閾值", 10, 250, 50, 5)
                canny_high = st.slider("Canny 高閾值", 50, 400, 150, 5)
                if canny_low >= canny_high:
                    st.warning("⚠️ Canny 低閾值不可大於或等於高閾值，系統已自動放寬高閾值。")
            else:
                st.info("🖱️ 直接在右側原圖上用滑鼠拖曳綠色四邊形的**四個頂點**或**按住框內平移**，放開滑鼠立刻拉正！")

    # 功能 2 設定
    with st.expander("✨ 功能 2：光影補償與掃描增強", expanded=True):
        use_f2 = st.checkbox("✅ 啟用文件增強", value=True)
        enhance_mode = "CLAHE 均勻補光 (保留色彩)"
        clip_limit, block_size, c_val = 4.0, 21, 10
        if use_f2:
            enhance_mode = st.radio(
                "增強模式",
                ["CLAHE 均勻補光 (保留色彩)", "去陰影 + 自適應二值化 (黑白掃描)"]
            )
            if enhance_mode == "CLAHE 均勻補光 (保留色彩)":
                clip_limit = st.slider("CLAHE 補光對比強度", 1.0, 10.0, 4.0, 0.5)
            else:
                block_size = st.slider("二值化鄰域大小 (奇數)", 7, 61, 21, 2)
                c_val = st.slider("二值化背景過濾常數 C", 1, 30, 10)

    # 功能 3 設定
    with st.expander("🔒 功能 3：敏感個資偵測與隱私遮蔽", expanded=False):
        use_f3 = st.checkbox("✅ 啟用隱私去識別化", value=False)
        detect_face, detect_text = True, True
        redact_style = "馬賽克 (Pixelate)"
        redact_strength, morph_w = 14, 22
        if use_f3:
            detect_face = st.checkbox("偵測人臉 / 證件照", value=True)
            detect_text = st.checkbox("偵測密集文字 / 條碼區塊", value=True)
            if not detect_face and not detect_text:
                st.warning("⚠️ 請至少勾選一項偵測目標（人臉或文字），否則不會進行遮蔽。")
            redact_style = st.radio("遮蔽樣式", ["馬賽克 (Pixelate)", "高斯模糊 (Blur)", "黑條塗銷 (Blackout)"])
            if redact_style != "黑條塗銷 (Blackout)":
                redact_strength = st.slider("馬賽克顆粒 / 模糊強度", 3, 40, 14)
            if detect_text:
                morph_w = st.slider("文字行水平融合寬度", 5, 50, 22)

    # 功能 4 設定
    with st.expander("🖍️ 功能 4：HSV 螢光筆重點萃取", expanded=False):
        use_f4 = st.checkbox("✅ 啟用螢光筆重點凸顯", value=False)
        hl_color = "黃色螢光筆 (Yellow)"
        h_tol, s_min, bg_dim = 15, 100, 0.55
        if use_f4:
            hl_color = st.radio(
                "螢光筆顏色",
                ["黃色螢光筆 (Yellow)", "粉紅螢光筆 (Pink/Magenta)", "綠色螢光筆 (Green)", "藍色螢光筆 (Cyan/Blue)"]
            )
            h_tol = st.slider("色相容許範圍 (±H)", 3, 35, 15)
            s_min = st.slider("最低飽和度過濾 (S)", 30, 230, 100)
            bg_dim = st.slider("非重點背景壓暗程度", 0.1, 1.0, 0.55, 0.05)

    # 功能 5 設定
    with st.expander("🩹 功能 5：指定區域污漬/浮水印修復", expanded=False):
        use_f5 = st.checkbox("✅ 啟用影像修復 (Inpainting)", value=False)
        inpaint_method = "Telea 快速行進法"
        if use_f5:
            inpaint_method = st.radio("修復演算法", ["Telea 快速行進法", "Navier-Stokes 流體力學法"])
            st.info("🖱️ 直接在主畫面用滑鼠**拖曳紫色圓圈**對準污漬，或**拖曳圓圈右側小白點**調整修復大小！")

# --- 主畫面執行與對照顯示（統一 640x440 視窗比例，整齊對稱） ---

if raw_bgr is None:
    st.warning("⚠️ 尚未載入有效圖片！請從左側邊欄選擇「使用內建測試文件」、上傳一張正確格式的圖片，或使用攝影機拍攝。")
    st.stop()

active_steps = []
if use_f1: active_steps.append("1.透視校正")
if use_f5: active_steps.append("5.區域修復")
if use_f2: active_steps.append("2.光影增強")
if use_f4: active_steps.append("4.螢光筆萃取")
if use_f3: active_steps.append("3.隱私遮蔽")

st.info(f"⚡ **目前啟用中的處理管線**：{' ➔ '.join(active_steps) if active_steps else '無（顯示原圖）'}")

col1, col2 = st.columns(2)
h_raw, w_raw = raw_bgr.shape[:2]
processed = raw_bgr.copy()

with col1:
    st.subheader("原始輸入影像")
    if use_f1 and not auto_f1:
        try:
            quad_pts = interactive_quad_editor(raw_bgr)
            processed, _, warp_warn = warp_from_points(raw_bgr, quad_pts)
            if warp_warn:
                st.warning(warp_warn)
        except Exception as e:
            st.error(f"❌ 透視校正計算發生異常，已維持原圖顯示：{e}")

        c_tip, c_rst = st.columns([3, 1])
        with c_tip:
            st.caption("🟢 拖曳四個角落控制點可貼合任意歪斜四邊形；按住綠框內部可整體移動")
        with c_rst:
            if st.button("重設綠框", use_container_width=True):
                st.session_state["quad_reset_cnt"] = st.session_state.get("quad_reset_cnt", 0) + 1
                st.rerun()

    elif use_f1 and auto_f1:
        try:
            quad_pts, detected_flag = auto_detect_quad(raw_bgr, canny_low, canny_high)
            processed, ordered_rect, warp_warn = warp_from_points(raw_bgr, quad_pts)
            preview = raw_bgr.copy()
            box_color = (0, 255, 0) if detected_flag else (0, 165, 255)
            cv2.polylines(preview, [ordered_rect.astype(np.int32)], True, box_color, max(3, int(w_raw / 200)))
            for pt in ordered_rect.astype(np.int32):
                cv2.circle(preview, tuple(pt), max(6, int(w_raw / 120)), (0, 0, 255), -1)
            view_preview, _ = fit_to_viewport(preview)
            st.image(cv2.cvtColor(view_preview, cv2.COLOR_BGR2RGB), use_container_width=True)
            if warp_warn:
                st.warning(warp_warn)
            elif detected_flag:
                st.caption("🟢 綠框：已自動鎖定文件四頂點（取消上方「自動尋找」可改用滑鼠拖曳四邊形）")
            else:
                st.caption("🟠 橘框：未偵測到完整四邊形，建議取消勾選「自動尋找」，直接用滑鼠拖曳四邊形")
        except Exception as e:
            st.error(f"❌ 自動邊緣偵測發生異常：{e}")
            view_raw, _ = fit_to_viewport(raw_bgr)
            st.image(cv2.cvtColor(view_raw, cv2.COLOR_BGR2RGB), use_container_width=True)
    else:
        view_raw, _ = fit_to_viewport(raw_bgr)
        st.image(cv2.cvtColor(view_raw, cv2.COLOR_BGR2RGB), use_container_width=True)

# --- 執行功能 5 互動拖曳與處理管線 ---
redacted_count = 0

if use_f5:
    st.divider()
    sub_f5_l, _ = st.columns(2)
    with sub_f5_l:
        st.subheader("🩹 功能 5：污漬 / 浮水印修復準星")
        try:
            inpaint_x, inpaint_y, inpaint_r = interactive_circle_editor(processed)
        except Exception as e:
            st.error(f"❌ 修復準星元件載入異常：{e}")
            inpaint_x, inpaint_y, inpaint_r = 0.5, 0.5, 20

        c_itip, c_irst = st.columns([3, 1])
        with c_itip:
            st.caption("🟣 按住紫圈內部拖曳移動位置；按住圓周右側小白點拖曳調整修復半徑")
        with c_irst:
            if st.button("重設準星", use_container_width=True):
                st.session_state["circle_reset_cnt"] = st.session_state.get("circle_reset_cnt", 0) + 1
                st.rerun()

    try:
        processed = feature_5_inpainting(processed, inpaint_x, inpaint_y, inpaint_r, inpaint_method)
    except Exception as e:
        st.error(f"❌ 功能 5 影像修復執行失敗：{e}")

if use_f2:
    try:
        processed = feature_2_doc_enhance(processed, enhance_mode, block_size, c_val, clip_limit)
    except Exception as e:
        st.error(f"❌ 功能 2 光影增強執行失敗：{e}")

if use_f4:
    try:
        processed, _ = feature_4_hsv_highlight(processed, hl_color, h_tol, s_min, 100, bg_dim)
    except Exception as e:
        st.error(f"❌ 功能 4 螢光筆萃取執行失敗：{e}")

if use_f3:
    try:
        processed, redacted_count = feature_3_privacy_redaction(processed, detect_face, detect_text, redact_style, redact_strength, morph_w)
    except Exception as e:
        st.error(f"❌ 功能 3 隱私遮蔽執行失敗：{e}")

with col2:
    st.subheader("處理後結果")
    if processed is not None and processed.size > 0:
        view_processed, _ = fit_to_viewport(processed)
        st.image(cv2.cvtColor(view_processed, cv2.COLOR_BGR2RGB), use_container_width=True)
        h_out, w_out = processed.shape[:2]
        info_txt = f"📐 實際輸出解析度：{w_out} × {h_out} px"
        if use_f3:
            info_txt += f" ｜ 🔒 已遮蔽 {redacted_count} 個隱私區域"
        st.caption(info_txt)
    else:
        st.error("❌ 處理結果影像為空，請檢查輸入圖片或參數設定。")

st.divider()
try:
    if processed is not None and processed.size > 0:
        result_rgb = cv2.cvtColor(processed, cv2.COLOR_BGR2RGB)
        result_pil = Image.fromarray(result_rgb)
        buf = io.BytesIO()
        result_pil.save(buf, format="PNG")

        st.download_button(
            label="⬇️ 下載處理後高畫質圖片 (PNG 原尺寸無黑邊)",
            data=buf.getvalue(),
            file_name="processed_document.png",
            mime="image/png",
            type="primary"
        )
except Exception as e:
    st.error(f"❌ 產生下載檔案時發生錯誤：{e}")
