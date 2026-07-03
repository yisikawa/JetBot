# JetBot カメラ不具合 診断レポート

- 実施日: 2026-07-02
- 対象機体: JetBot (Jetson Nano)
  - eth0: `jetbot@192.168.111.15`
  - wlan0: `jetbot@192.168.111.16`
- OS/BSP: L4T R32.5.1 (Ubuntu 18.04, `nvidia-l4t-core 32.5.1-20210519110732`)

## 結論

**カメラ不具合の原因はソフトウェアではなくハードウェア(CSIリボンケーブルのデータ線側)の問題。**
I2C(制御線)は正常に通信できているが、CSI(高速データ線)側でフレームが一切転送されず、`nvargus-daemon` がタイムアウト後にSEGVでクラッシュする状態がクリーン再起動後も再現した。

## 環境構成

JetBotは公式 [NVIDIA-AI-IOT/jetbot](https://github.com/NVIDIA-AI-IOT/jetbot) v0.4.3 をDocker構成で稼働。

| コンテナ | イメージ | 役割 |
|---|---|---|
| `jetbot_jupyter` | `jetbot/jetbot:jupyter-0.4.3-32.5.0` | JupyterLab (`:8888`)。`/home/jetbot` を `/workspace` にマウント |
| `jetbot_display` | `jetbot/jetbot:display-0.4.3-32.5.0` | ステータス表示アプリ |

両コンテナとも `--privileged --restart always`、`docker/jupyter/enable.sh` により起動。
`jetbot` パッケージ本体(`traitlets`含む)はコンテナ内にのみ存在し、ホストのPython環境には無い。

Gitリポジトリはブランチ `v0.4.3` で `origin/v0.4.3` と同期済み。未コミット差分はノートブック3件の実行結果キャッシュのみ(コード変更なし)。

## 経緯

### 1. 初期状態(調査開始時)

起動時カーネルログ:
```
imx219 6-0010: imx219_board_setup: error during i2c read probe (-121)
imx219: probe of 6-0010 failed with error -121
```
- I2Cバス6(`i2cdetect -y -r 6`)の0x10番地に応答なし
- `/dev/video0` が生成されず
- `collision_avoidance/data_collection.ipynb` に記録されたエラー: `RuntimeError: Could not initialize camera.`

→ CSIリボンケーブルの接触不良を疑い、ユーザーがケーブルを再接続。

### 2. ケーブル再接続後

ドライバの再バインド(`echo 6-0010 > /sys/bus/i2c/drivers/imx219/unbind` → `bind`)を実行したところ:
```
imx219 6-0010: tegracam sensor driver:imx219_v2.0.6
vi 54080000.vi: subdev imx219 6-0010 bound
```
- `/dev/video0` が生成された
- I2Cバス6の0x10番地が `UU`(カーネルドライバ使用中)に変化
- `gst-launch-1.0 nvarguscamerasrc` がセンサーモード一覧(3264×2464, 1920×1080等)を正しく返答

→ I2C(制御チャネル)は復旧を確認。

### 3. フレーム取得テスト(失敗)

`nvargus-daemon` のジャーナルログ:
```
Error: waitCsiFrameStart timeout guid 1
SCF: Error Timeout: ISP port 0 timed out! (NvIspHw.cpp, waitIspFrameEnd)
nvargus-daemon.service: Main process exited, code=killed, status=11/SEGV
```
- CSIデータ線からのフレーム開始信号(`waitCsiFrameStart`)がタイムアウト
- `nvargus-daemon` がSEGVでクラッシュ(systemdが自動再起動)
- クライアント側(GStreamer/OpenCV経由のCamera実装)は `nvbuf_utils: dmabuf_fd -1 mapped entry NOT found` → `RuntimeError: Could not read image from camera.`

副次的に判明した点: `nvargus-daemon` クラッシュ時に `/tmp/argus_socket` が再生成されるため、`jetbot_jupyter` コンテナ(バインドマウントは起動時点のinodeを参照)が古いソケットを掴んだままになり `Connection refused` になる。この場合は `docker restart jetbot_jupyter` で復旧する(ただし今回の根本原因はこれとは別)。

### 4. 切り分けのためのフル再起動

実機を完全再起動し、クリーンな状態(daemon起動→ドライバ初期化→コンテナ起動という正しい順序)で再検証。

- ホスト直接キャプチャ(`gst-launch-1.0` on host)
- コンテナ内キャプチャ(`docker exec jetbot_jupyter python3 -c "from jetbot import Camera..."`)

**両方とも同一の失敗を再現。** 状態依存(セッション中の手動操作の副作用)ではなく、恒常的なハードウェア/信号レベルの問題であると確認。

## 根拠(なぜハードウェア問題と判断したか)

- I2C(SDA/SCL、2線)は正常 = センサーへの電源・制御・コネクタの基本接触はできている
- CSI(高速差動データ線、複数レーン)からは1フレームも転送されない
- 制御線は通るがデータ線が通らない、という組み合わせは、リボンケーブルのデータ線側のみが浮いている・断線している場合の典型的な症状
- L4Tライブラリのバージョン不一致(コンテナ vs ホスト)を疑ったが、コンテナ内の `libnvbuf_utils.so` はホストと同一ファイル(タイムスタンプ一致)がマウントされており、否定された
- ノートブックに残っていた過去の実行結果(2021年6月頃のタイムスタンプ)にも同種のカメラエラーが記録されており、**この故障は長期間(数年単位)存在していた可能性がある**

## 推奨アクション(優先順)

1. **リボンケーブルの再々確認**: 両端を完全に抜き、端子の汚れ・折れを目視確認した上で、まっすぐ・奥まで挿し直す(斜め挿しは特定レーンのみ接触不良を起こしやすい)
2. **ケーブル交換**: 安価なため優先的に試す価値あり。白い筋や折り目があれば断線の可能性が高い
3. **カメラモジュール交換**: IMX219はRaspberry Pi Camera V2と同一モジュールのため、Raspberry Piがあれば故障切り分けに流用可能

## 参考: 主要コマンド

```bash
# I2Cバス確認(カメラ用バスは6、コネクタ違いで1の場合もある)
sudo i2cdetect -y -r 6

# ドライバ再バインド(ホットプラグ的な再認識)
echo 6-0010 | sudo tee /sys/bus/i2c/drivers/imx219/unbind
echo 6-0010 | sudo tee /sys/bus/i2c/drivers/imx219/bind

# デーモン状態
sudo systemctl status nvargus-daemon
sudo journalctl -u nvargus-daemon --no-pager -b

# コンテナ内でのカメラテスト
sudo docker exec jetbot_jupyter python3 -c "
from jetbot import Camera
import time
cam = Camera.instance(width=224, height=224)
time.sleep(2)
print(cam.value.shape)
cam.stop()
"

# ソケットのstale bind mount復旧(daemonクラッシュ後)
sudo docker restart jetbot_jupyter
```
