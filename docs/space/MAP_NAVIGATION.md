# Space 列表與平面圖導覽

開啟 `/space/` 會顯示列表。從列表可直接定位教室。點擊主圖上的房間會回到列表，翻到該教室的卡片並展開詳細資訊。從地圖來的詳細資訊提供「← 返回平面圖」，恢復進入列表前的樓層、縮放與捲動位置。同樓層切換教室仍可返回原視角，選到其他樓層時使用「在平面圖定位」。`#classroom-ID` 與 `#directory-CODE` 連結直接開啟同一套列表詳細資訊。

點擊地圖時，如搜尋、用途或容量條件排除教室，介面調整有衝突的條件並顯示調整項目。一般篩選仍維持使用者設定，並把已選取但被排除的教室卡片保留在結果上方。手機版詳細面板底部固定，頂端提供定位與返回操作，仍可看到上方卡片。桌面沿用官方圖的局部位置預覽。

## 點擊偏差與修正

原版在每個定位點上放固定 31 CSS px 的按鈕。按鈕大小與房間圖形及縮放無關，造成房間內空白點不到，窄螢幕的相鄰命中區也可能重疊。舊版切換模式還會重新建立地圖，且未記錄圖面捲動值。

主圖以原始長寬比渲染。SVG 疊在圖片實際渲染矩形上，`viewBox` 取瀏覽器讀到的原圖像素尺寸。圖片與 SVG 共用相同縮放容器和捲動區，無額外 `object-fit` 留白或 CSS 變形換算。SVG 只接受形狀內部點擊，相鄰邊界保留間隙。滑鼠或手指移動超過 7 CSS px 就視為拖曳。互動區可用 Tab 導覽及 Enter 或空白鍵操作。

同一頁面以樓層快取地圖資料。地圖進入列表前記住原本的捲動像素、倍率與圖片中心。回到相同尺寸時使用原捲動像素，尺寸已有變化時按圖片比例恢復觀看中心。「定位」依目前選取的互動區中心或定位點重新置中，倍率至少 150%。瀏覽器上一頁與下一頁仍依教室網址切換。

## 官方區域與待校正清單

從六張原始 PNG 的連續房間色塊量測 114 個內縮矩形、2 個弧形多邊形（268、371）。`measure_regions.py` 在量測前核對原圖 SHA-256 與尺寸，既有百分比座標只用來和對應房號配對。量測資料記錄在 `www/space/assets/official-regions.json`。原圖換網址、尺寸不吻合，或房間位置經管理員調整後，會使用目前儲存的定位點。管理介面仍可儲存及清除點位，區域覆核則以原圖量測並更新區域資料。官方原圖與列錄仍使用暨南大學管理學院來源。

| 樓層 | 已量測互動區 | 待校正，沿用定位點 |
| --- | ---: | --- |
| B1 | 12 | B08 |
| 1F | 19 |  |
| 2F | 26 |  |
| 3F | 25 | 303、309、313、316、351 |
| 4F | 29 | 406 |
| 5F | 5 |  |

5F 教師研究室 `5003～5119` 是官方群組，保留列表項目，未配置個別位置。新建或換過平面圖的非官方房間依管理員儲存的座標提供定位點。

## 截圖

- [桌面列表與 241 詳情](screenshots/final/desktop-list.png)
- [桌面 241 局部位置預覽](screenshots/final/desktop-detail.png)
- [桌面恢復 150% 平面圖](screenshots/final/desktop-return-map.png)
- [手機 203 詳情與返回按鈕](screenshots/final/mobile-list-return.png)
- [手機恢復 200% 平面圖](screenshots/final/mobile-map-restored.png)


## 修改檔案與工作區

- 前端修改 `index.html`、`space.css` 和 `space.js`。新增 `floor-map.js` 與 `assets/official-regions.json`。
- 測試修改 `browser_test.py` 與 `browser_official.py`。新增 `measure_regions.py` 和 `test_map_regions.py`。
- 說明修改 `README.md`、`TEST_RESULTS.md` 與 `UI_UX.md`。新增本頁及上列五張截圖。
- 分支為 `feature/space`，全部 49 個工作區變更都在 Space 範圍。下列包含前次開發已留在工作區的變更。

### git diff --stat

```text
 modules/space/db.py     | 109 ++++++++++---
 modules/space/router.py | 396 ++++++++++++++++++++++++++++++++++++++++++++++--
 www/space/index.html    | 157 +++++++++++++++++--
 3 files changed, 613 insertions(+), 49 deletions(-)
```

### git status --short --untracked-files=all

```text
 M modules/space/db.py
 M modules/space/router.py
 M www/space/index.html
?? docs/space/MAP_NAVIGATION.md
?? docs/space/OFFICIAL_DATA.md
?? docs/space/README.md
?? docs/space/TEST_RESULTS.md
?? docs/space/UI_UX.md
?? docs/space/screenshots/admin.png
?? docs/space/screenshots/final/desktop-detail.png
?? docs/space/screenshots/final/desktop-list.png
?? docs/space/screenshots/final/desktop-return-map.png
?? docs/space/screenshots/final/mobile-list-return.png
?? docs/space/screenshots/final/mobile-map-restored.png
?? docs/space/screenshots/mobile.png
?? docs/space/screenshots/official/1F.png
?? docs/space/screenshots/official/2F.png
?? docs/space/screenshots/official/3F.png
?? docs/space/screenshots/official/4F.png
?? docs/space/screenshots/official/5F.png
?? docs/space/screenshots/official/B1.png
?? docs/space/screenshots/public.png
?? docs/space/screenshots/ui/list-mode-official.png
?? docs/space/screenshots/ui/list-mode.png
?? docs/space/screenshots/ui/location-preview.png
?? docs/space/screenshots/ui/map-mode-official.png
?? docs/space/screenshots/ui/map-mode.png
?? docs/space/screenshots/ui/mobile-locate-official.png
?? docs/space/screenshots/ui/mobile-locate.png
?? docs/space/screenshots/ui/official-location-241.png
?? modules/space/models.py
?? modules/space/official.py
?? modules/space/official_catalog.json
?? tests/space/browser_official.py
?? tests/space/browser_test.py
?? tests/space/generate_demo.py
?? tests/space/measure_regions.py
?? tests/space/serve_browser.py
?? tests/space/test_map_regions.py
?? tests/space/test_space.py
?? www/space/assets/demo-panorama.png
?? www/space/assets/demo-plan.svg
?? www/space/assets/official-regions.json
?? www/space/floor-map.js
?? www/space/space.css
?? www/space/space.js
?? www/space/vendor/LICENSE
?? www/space/vendor/pannellum.css
?? www/space/vendor/pannellum.js
```
