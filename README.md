# 📄 智慧文件與隱私去識別化工作站 (Smart Document & Privacy Redaction Workstation)

🔗 **執行 URL (Live Demo)**：[https://smart-doc-redactor-wdgswbedxwtqkxdjykupsq.streamlit.app/](https://smart-doc-redactor-wdgswbedxwtqkxdjykupsq.streamlit.app/)

基於 **Python**、**Streamlit** 與 **OpenCV** 開發的互動式文件影像處理系統，整合客製化 HTML5 雙向拖曳畫布元件，提供從文件透視拉正、光影掃描增強、螢光筆萃取、污漬修復到敏感個資去識別化的一站式處理流程[cite: 22]。

---

## 📋 功能清單

* **1. 文件邊緣偵測與透視校正 (Perspective Correction)**
  * **自動輪廓鎖定**：利用 Canny 邊緣偵測與形態學閉運算自動尋找文件四邊形頂點並執行四點透視變換。
  * **手動雙向拖曳校正**：支援直接在原圖上用滑鼠拖曳綠色四邊形框的四個頂點或整體平移，即時將歪斜文件拉正。
* **2. 光影補償與掃描增強 (Light Compensation & Enhancement)**
  * **CLAHE 均勻補光（保留色彩）**：在 `LAB` 色彩空間針對亮度通道進行限制對比度自適應直方圖均衡化，消除陰影並保留原始色彩。
  * **去陰影 + 自適應二值化（黑白掃描）**：透過形態學膨脹與中值濾波估計背景光照，相減正規化後套用高斯自適應閾值，輸出高對比黑白掃描件。
* **3. 敏感個資偵測與隱私遮蔽 (Privacy Redaction)**
  * **人臉與證件照偵測**：結合 Haar Cascade 分類器與 `YCrCb` 膚色空間過濾。
  * **密集文字與條碼偵測**：利用形態學梯度、Otsu 二值化與水平閉運算融合文字行，並以筆畫填充率與水平黑白跳變次數過濾雜訊與人像五官誤判。
  * **多元遮蔽樣式**：支援「馬賽克」、「高斯模糊」與「黑條塗銷」。
* **4. HSV 螢光筆重點萃取 (HSV Highlighter Extraction)**
  * 轉換至 `HSV` 色彩空間擷取**黃色、粉紅、綠色、藍色**螢光筆標記區域，並將非重點背景壓暗轉為灰階以凸顯重點。
* **5. 指定區域污漬 / 浮水印修復 (Interactive Inpainting)**
  * 內建雙向拖曳紫色圓形修復準星，支援滑鼠拖曳定位與縮放半徑，並提供 **Telea 快速行進法** 與 **Navier-Stokes 流體力學法** 進行影像修復。
* **6. 介面防呆與原畫質匯出**
  * 所有模式切換採用唯讀單選按鈕（`st.radio`）防止誤輸入，具備檔案大小、格式損毀與退化多邊形保護機制，並支援一鍵下載原始解析度無黑邊 PNG 圖片[cite: 22]。

---

## 🖱️ 操作方式

1. **選擇圖片來源**：於左側邊欄「1️⃣ 選擇圖片來源」點選「使用內建測試文件」、「上傳本機圖片」（支援 JPG / PNG / WEBP，上限 30MB）或「即時攝影機拍照」。
2. **啟用與調整處理管線**：於左側邊欄「2️⃣ 影像處理管線設定」勾選欲啟用的功能模組（可單獨使用或多重疊加，系統執行順序為：`透視校正 ➔ 區域修復 ➔ 光影增強 ➔ 螢光筆萃取 ➔ 隱私遮蔽`）。
3. **互動式畫布微調**：
   * **手動透視校正**：取消勾選「自動尋找文件四邊形輪廓」後，直接用滑鼠拖曳原圖上的綠色四邊形頂點對準文件四角，放開滑鼠即自動更新。
   * **指定區域修復**：勾選「啟用影像修復」後，於下方互動視窗按住紫色圓圈拖曳至污漬或浮水印處，或拖曳圓周右側小白點調整修復範圍。
4. **檢視對照與下載結果**：右側「處理後結果」視窗將即時同步顯示處理後影像，確認無誤後點擊頁面最下方「⬇️ 下載處理後高畫質圖片」即可儲存 PNG 檔案[cite: 22]。

---

## 🛠️ 使用技術

* **程式語言**：Python 3
* **網頁介面與雙向元件**：Streamlit、`streamlit.components.v1`、HTML5 Canvas、JavaScript
* **影像處理與電腦視覺**：OpenCV (`opencv-python-headless`)、NumPy、Pillow (PIL)
* **版本控制與雲端部署**：Git / GitHub、Streamlit Community Cloud[cite: 22]

---

## 📸 執行截圖

### 1. 文件邊緣偵測與透視校正（自動鎖定 / 手動四邊形拖曳）
![文件邊緣偵測與透視校正](screenshots/feature1_perspective.png)

### 2. 光影補償與掃描增強（CLAHE 均勻補光 / 黑白二值化）
![光影補償與掃描增強](screenshots/feature2_enhance.png)

### 3. 敏感個資偵測與隱私遮蔽（人臉與文字去識別化）
![敏感個資偵測與隱私遮蔽](screenshots/feature3_privacy.png)

### 4. HSV 螢光筆重點萃取（重點標記凸顯）
![HSV 螢光筆重點萃取](screenshots/feature4_highlight.png)

### 5. 指定區域污漬 / 浮水印修復（雙向拖曳修復準星）
![指定區域污漬與浮水印修復-1](screenshots/feature5_inpaint-1.png)

![指定區域污漬與浮水印修復-2](screenshots/feature5_inpaint-2.png)
