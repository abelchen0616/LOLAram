name: Auto Update LoL Hextech Meta Data

on:
  schedule:
    # 每天 UTC 20:00 執行（台灣時間每天凌晨 04:00）
    - cron: '0 20 * * *'
  # 允許在 GitHub 網頁的 Actions 分頁手動點擊執行測試
  workflow_dispatch:

# 賦予自動 commit 與 push 的寫入權限
permissions:
  contents: write

jobs:
  update-meta:
    runs-on: ubuntu-latest

    steps:
      - name: 1. 檢出專案程式碼
        uses: actions/checkout@v4

      - name: 2. 設定 Python 環境
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: 3. 安裝相依套件
        run: |
          python -m pip install --upgrade pip
          pip install requests beautifulsoup4

      - name: 4. 執行爬蟲更新資料
        run: python update_meta.py

      - name: 5. 檢查變更並自動 Commit & Push
        run: |
          git config --local user.email "github-actions[bot]@users.noreply.github.com"
          git config --local user.name "github-actions[bot]"
          git add meta_data.json
          # 僅在 meta_data.json 有實際變動時才 commit，避免產生空紀錄
          if git diff --staged --quiet; then
            echo "資料無變動，跳過 Commit。"
          else
            git commit -m "chore: auto-update meta_data.json ($(date +'%Y-%m-%d'))"
            git push
          fi