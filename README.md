# 混み具合ダッシュボード (Flask + Socket.IO)

101~108, 201~209, 301~308 の 25 クラスの混み具合をリアルタイム共有するアプリです。

## 必要環境
- Windows 10+
- Python 3.8+

## 使い方 (簡単)
1. 本フォルダで `run.bat` をダブルクリック
2. ブラウザで `http://localhost:8000` を開く（閲覧用）
3. 管理画面は `http://localhost:8000/admin`（初期パスコード: `1234`）
   - パスコードは環境変数 `ADMIN_PASSCODE` で変更可能

## 手動実行
```powershell
# 仮想環境作成と起動
py -m venv venv
venv\Scripts\python -m pip install --upgrade pip
venv\Scripts\pip install -r requirements.txt

# 実行（ポート変更やパスコード設定可能）
set ADMIN_PASSCODE=1234
set PORT=8000
venv\Scripts\python app.py
```
- 表示: `http://localhost:8000`
- 管理: `http://localhost:8000/admin`

## 仕組み
- Flask でページ配信
- Flask-SocketIO でリアルタイム更新
- `data.json` に状態を保存（アプリ再起動後も引き継ぎ）
- 状態: `normal` / `busy` / `very_busy` / `closed` + 任意の人数

## 公開（どこからでもアクセス可能にする）
Render を使うと無料枠で簡単に公開できます。

### 手順（Render）
1. GitHub にこのフォルダをリポジトリとしてプッシュ
2. `https://render.com` にサインアップ → New + → Web Service
3. GitHub のリポジトリを選択
4. 設定
   - Environment: `Python`
   - Build Command: `pip install --upgrade pip && pip install -r requirements.txt && pip install gunicorn`
   - Start Command: `gunicorn -k eventlet -w 1 -b 0.0.0.0:$PORT app:app`
   -（または本リポジトリの `render.yaml` を使って Blueprint から作成）
5. Environment Variables
   - `ADMIN_PASSCODE`: 管理ページのパスコード（必ず変更）
6. デプロイ後、表示用: `[RenderのURL]/`、管理: `[RenderのURL]/admin`

### 注意
- 無料枠はスリープあり。常時起動が必要なら有料プランを検討。
- 複数人が同時に更新する場合でもリアルタイム反映されます。

### （オプション）Cloudflare Tunnel で一時公開
ローカルPCから一時的に URL 共有したい場合は Cloudflare Tunnel が便利です（学校/文化祭当日の短期公開など）。
- Cloudflare アカウント作成 → Cloudflare Tunnel（Cloudflared）をインストール
- `cloudflared tunnel --url http://localhost:8000` を実行
- 表示された一時 URL を共有（停止で無効化）

## QRコード限定アクセス（学校内配布用）
外部から勝手に見られないように、QRコード経由の人だけに閲覧権限を与えられます。

### 設定
- 環境変数 `ACCESS_TOKEN` を任意の長い文字列に設定
  - 例）Render なら Dashboard → Service → Environment → Add → `ACCESS_TOKEN`
  - ローカルなら PowerShell で `set ACCESS_TOKEN=xxxxx` → `run.bat` 実行

### 使い方
1. 公開URLを仮に `https://example.onrender.com` とします
2. QRリンク（配布用URL）を作る:
   - `https://example.onrender.com/access?t=xxxxx&next=/` （xxxxx は `ACCESS_TOKEN` と同じ）
3. このURLでQRコードを作成（任意のQR生成サイト/アプリでOK）
4. 生徒/来場者はQRを読み取る → 自動でクッキーが設定され `/` にリダイレクト → 以後その端末では閲覧可能

### 補足
- クッキーはブラウザのセッション存続中有効（閉じると消えることあり）
- `ACCESS_TOKEN` を変更すれば既存のクッキーは無効化
- Socket.IO 接続や更新APIもクッキー必須（直リンク防止）
