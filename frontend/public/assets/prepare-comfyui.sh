#!/bin/sh
""":"
set -eu
umask 077
if command -v python3.12 >/dev/null 2>&1; then
    exec python3.12 "$0" "$@"
fi
case "$(uname -s)/$(uname -m)" in
    Linux/x86_64) triple=x86_64-unknown-linux-gnu; sha=c85811d35971d06612585a057db3b71806378df6ea8476275fb16aa5c9fe56a0 ;;
    Darwin/arm64) triple=aarch64-apple-darwin; sha=0de87cfc2649849da10a54084f87fd01fa1e653478e32eee92198c213550e15c ;;
    *) echo 'Use Python 3.12 with --source-only on this platform.' >&2; exit 1 ;;
esac
base="${XDG_DATA_HOME:-$HOME/.local/share}/lds/comfyui-bootstrap"
runtime="$base/$sha"
if [ ! -f "$runtime/.verified" ]; then
    mkdir -p "$base"
    if [ -e "$runtime" ] || [ -L "$runtime" ]; then
        echo "The existing Python location at $runtime is incomplete. Its files were preserved." >&2
        exit 1
    fi
    stage=$(mktemp -d "$base/.python-XXXXXXXX")
    cleanup() {
        if [ -n "$stage" ]; then
            case "$stage" in "$base"/.python-*) rm -rf -- "$stage" ;; esac
        fi
    }
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
    archive="$stage/python.tar.gz"
    url="https://lds.perfectgf.fr/models/tools/$sha/cpython-3.12.16%2B20261123-$triple-install_only_stripped.tar.gz"
    curl --fail --show-error --proto '=https' --output "$archive" "$url"
    if command -v sha256sum >/dev/null 2>&1; then
        actual=$(sha256sum "$archive")
    else
        actual=$(shasum -a 256 "$archive")
    fi
    [ "${actual%% *}" = "$sha" ] || { echo 'Managed Python checksum mismatch.' >&2; exit 1; }
    tar -xzf "$archive" -C "$stage"
    "$stage/python/bin/python3.12" -V
    rm -f -- "$archive"
    touch "$stage/.verified"
    if ln -sn "$stage" "$runtime" 2>/dev/null; then
        stage=''
    elif [ ! -L "$runtime" ] || [ ! -f "$runtime/.verified" ]; then
        echo "Could not publish the verified runtime at $runtime." >&2
        exit 1
    fi
    cleanup
    trap - EXIT HUP INT TERM
fi
exec "$runtime/python/bin/python3.12" "$0" "$@"
":"""


"""Prepare the pinned ComfyUI source and its environment on Linux or macOS."""

import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.request import HTTPRedirectHandler, build_opener
import zipfile

ROOT = 'https://lds.perfectgf.fr/models/tools'
SOURCE_HASH = '618bda67bfefcc3920973055f75fe2ec392d3abf1aaaa972532999047cc764f8'
SOURCE_FOLDER = 'ComfyUI-a277b5bf213e8a44fa34817b7770b54f86ef4cea'
MARKER = '.lds-comfyui-source'

# Each package, then the SHA-256 of every file of it that the platform can use.
# pip refuses anything else, whatever the download server sends.
PACKAGES = {
    'linux': '''
aiohappyeyeballs==2.7.1 9243213661e29250eb41368e5daa826fc017156c3b8a11440826b2e3ed376472
aiohttp==3.14.5 20f085697d7e911f1f73c43ed03fafbed1e7121797e2eb5428efa80398060584 efc21a454892828368b11c2c780de0ff8bc991f73f6b99c6b66e56205470929b
aiosignal==1.4.0 053243f8b92b990551949e63930a839ff0cf0b0ebbe0597b0f3fb19e1a0fe82e
alembic==1.20.1 9970712cfb81ea26c8658d378aaa5b8f6ff9146e5bb111d70497c164016cf598
annotated-doc==0.0.7 6bc31bbbec6dfaaedc1676dbc11dbda96fe22a2b5c400e9ebad113fec44a9dc6
annotated-types==0.8.0 f072f4d804ea359e4eaf198b1af7a8b0943881a87f31bb764f8bf219bb9419e0
anyio==4.16.0 c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026
attrs==26.1.0 c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309
av==19.0.2 9c1da7aad0fa6c13b4a5c1e7985be0d13f8526a96284573acaf3d55ead6d3fe8
blake3==1.0.11 33424c686b291c7682b5816fe9320466dbc0a457ef7e15c273c804a2d70fea70
certifi==2026.11.20 7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f
charset-normalizer==3.5.3 26c6ad87bb79628954b52f8f7b9e18ab5cd9667546712ded9689fb7677e630d6 96e268b0cbda016ac519513294fcd17032264085b600abaac58b93049477e132 e5e4785d8a0adeadfbdf75f4efc357911842674651cbafd7e97f69b11ec3cbc6
click==8.5.1 8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37
comfy-aimdo==0.6.0 0f71c893f030303dea339fdf6e300414661dadabbb3f03d3e7c5b3c4a632c0fb 336a96a0aabe690c5955813a7a3013db670a586910ade798cdac4b0864eb22ac
comfy-angle==0.1.1 3d2fcab9386ebbb5653d66696fa8bcad329c1d1852ea4b61f286ea99485a840a
comfy-kitchen==0.2.41 19bdd7f8aaa35c512ef69393038ddca51f030bcabf6a7694fdf1660bcae8c66a ca16d4c4f4cdd8fb76af7261b9fcc4596b2111511077dd7cd7f4884b5f2686af
comfyui-embedded-docs==0.5.17 2e8744f0c5c958b36c8af036a0c55425173ab1fde4fdd0b30b0b5a50d7e6f495
comfyui-frontend-package==1.59.6 7564e716da2d1e122612f067bcffda6c3b9bc766f3b9f8c85fc44cf1d9c54f85
comfyui-workflow-templates==0.11.111 770ca4bfe8a6a021024e58c7689715f58281d97d48dab92ec1faa258c35929c3
comfyui-workflow-templates-core==0.3.402 722c47a3f4ab9ed4238c77c71971c370d6087c1cf15efc1e5d70013d66a0c05d
comfyui-workflow-templates-json==0.1.137 0ca5b17c14bfa9e654da3e9456a5b463d216fe0d3e6cb54c4314b32129a8ff82
comfyui-workflow-templates-media-api==0.3.84 c2d6a5999ac39e4f37f47ae231c92557defe5addb2cc6ab5c11410b4d5a2910a
comfyui-workflow-templates-media-assets-01==0.1.48 7733ed12867e95e6b8b39be20bcc73579c28e97e5a44086ffb977cc2c1c78c43
comfyui-workflow-templates-media-assets-02==0.1.34 355252ccac3295c4c39c2e8e920b944a842580e55f231cc406eeb697f77b19f6
comfyui-workflow-templates-media-image==0.3.160 d4a5c5541c7088f6adb1c7da41f5d7c1c14a037eda6a61cd8b4b76c251faaa93
comfyui-workflow-templates-media-other==0.3.229 ce3d98fa9d84b914c335fe5c9bc903cfefbe1932b1bc3cb6baef7f371b4bd435
comfyui-workflow-templates-media-video==0.3.101 6270fd61c8c3931b6f0031abac7d4c90ced624de6c7918bff85b89e6c3d7493c
einops==0.8.2 54058201ac7087911181bfec4af6091bb59380360f069276601256a76af08193
filelock==4.3.1 79e43df8e9fe509cd83a3899a7c186c8077cbbe4d200a1ed3705c2f3bb6bc487
frozenlist==1.8.0 0c18a16eab41e82c295618a77502e17b195883241c563b00f0aa5106fc4eaa0d 494a5952b1c597ba44e0e78113a7266e656b9794eec897b19ead706bd7074383
fsspec==2026.9.0 8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f
h11==0.16.0 63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86
hf-xet==1.8.0 29dab7c904cd1914a0439c6e1306c12c7497c8bd32290fbe563ebf51ca4b6d6d
httpcore2==2.16.2 16051ae2a42f776007543f32de9349a317b23d2cbb4e1456b4bac0e88b87419a
httpx2==2.16.2 f05c13aade4c45dbf1c9060647a1058f0acad62398fad96e741269edb33d46f5
huggingface-hub==2.4.0 42ecfd93ede47bdd333daebbf66a32d7bfe2e18752754fe4d2d4f98a0179d801
idna==3.20 ab7ae7122974553370f0bdb919e1a960b2cd1bc1ef0276416d896db81c14582c
jinja2==3.1.6 85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67
kornia==0.9.2 3b0340c196106fbdd4cbcd2186abe02e4f16c76c2b5e1a3c5e219c849fdd18db
kornia-rs==0.2.0 a5ccc43e7b54a845c4250dee107b62d221b4a76f6812a8041196784f4add342a
mako==1.4.3 723296007c870bfd6b3f0c3230dba7198096e5269297ebf5e4eff9e7ffa39d4f
markdown-it-py==4.3.0 7aa1511a46c39138de78d9eba92ce47e63124d8003fc98b3a351909e04239efa
markupsafe==3.0.4 8e124f974786f831d6043728e38296969d3579db8896fe004682f5758e613581
mdurl==0.1.2 84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8
mpmath==1.3.0 a0b2b9fe80bbcd81a6647ff13108738cfb482d481d826cc0e02f5b35e5c88d2c
multidict==7.2.1 08ea94663d9e7c25d14d78222f7aee906c472d4837766bec62477c38f6e419dc 1fb8c1a3480c130c3a6422d5f16f3cad6552bf08c2089dd288ba7134649183b5
networkx==3.7 e3fd2c13a7814cee3746340d8d7f8598a67f16a58bf47fb7f8793fab6efca1b0
numpy==2.5.5 704d819265e5d1064d932968e9ee85fff2103ccc78c05b878c06943ba27b8507
nvidia-cublas-cu12==12.8.4.1 8ac4e771d5a348c551b2a426eda6193c19aa630236b418086020df5ba9667142
nvidia-cuda-cupti-cu12==12.8.90 ea0cb07ebda26bb9b29ba82cda34849e73c166c18162d3913575b0c9db9a6182
nvidia-cuda-nvrtc-cu12==12.8.93 a7756528852ef889772a84c6cd89d41dfa74667e24cca16bb31f8f061e3e9994
nvidia-cuda-runtime-cu12==12.8.90 adade8dcbd0edf427b7204d480d6066d33902cab2a4707dcfc48a2d0fd44ab90
nvidia-cudnn-cu12==9.10.2.21 949452be657fa16687d0930933f032835951ef0892b37d2d53824d1a84dc97a8
nvidia-cufft-cu12==11.3.3.83 4d2dd21ec0b88cf61b62e6b43564355e5222e4a3fb394cac0db101f2dd0d4f74
nvidia-cufile-cu12==1.13.1.3 1d069003be650e131b21c932ec3d8969c1715379251f8d23a1860554b1cb24fc
nvidia-curand-cu12==10.3.9.90 b32331d4f4df5d6eefa0554c565b626c7216f87a06a4f56fab27c3b68a830ec9
nvidia-cusolver-cu12==11.7.3.90 4376c11ad263152bd50ea295c05370360776f8c3427b30991df774f9fb26c450
nvidia-cusparse-cu12==12.5.8.93 1ec05d76bbbd8b61b06a80e1eaf8cf4959c3d4ce8e711b65ebd0443bb0ebb13b
nvidia-cusparselt-cu12==0.7.1 f1bb701d6b930d5a7cea44c19ceb973311500847f81b634d802b7b539dc55623
nvidia-nccl-cu12==2.27.3 adf27ccf4238253e0b826bce3ff5fa532d65fc42322c8bfdfaf28024c0fbe039
nvidia-nvjitlink-cu12==12.8.93 81ff63371a7ebd6e6451970684f916be2eab07321b73c9d244dc2b4da7f73b88
nvidia-nvtx-cu12==12.8.90 5b17e2001cc0d751a5bc2c6ec6d26ad95913324a4adb86788c944f8ce9ba441f
packaging==26.4 81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2
pillow==13.0.0 42d63be3af4f9b951b199b0a9d23365d37ab14687e6d77b74940432c8515c4ca
propcache==0.5.4 2814ecd8e818f487bee4b0f921bc4d1c176cc5fc71ac0f072d0fa67eda4ac14b 62c60aec739ed00124573cce1178138fd690c7676352d67a37328c1cf51d7468
psutil==7.2.2 076a2d2f923fd4821644f5ba89f059523da90dc9014e85f8e45a5774ca5bc6f9
pydantic==2.14.4 653a2ad9f6d8858529c77c72717d0ea991d6c6837fe683246b2f4b2bbfc3fadc
pydantic-core==2.50.5 470bbc2495367f60d3ca849a8039e4c164701d10637e7743f4427d92651bdb6d
pydantic-settings==2.16.3 d1db16a2d34006323a1b42c0640898da58adfbad7ec30baaa9e2b18aafc08999
pygments==2.21.0 2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9
pyopengl==3.1.10 794a943daced39300879e4e47bd94525280685f42dbb5a998d336cfff151d74f
python-dotenv==1.2.4 42269a8a5b3fd54ffa6f3d84b18abed50064717576b4ecf03dc4a55d8aa04fdc
pyyaml==6.0.4 93bfb2459195406a518e2f487a9bbf01df240175f31e06f5a252ac6734c7bbf0
regex==2026.11.23 818b05f3f87c246d2221048381cd7af56c9bfee70df8296952789e8cfd652dbe
requests==2.34.2 2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0
rich==15.0.0 33bd4ef74232fb73fe9279a257718407f169c09b78a87ad3d296f548e27de0bb
safetensors==0.8.0 fd6f3f93c9a0a7cc2788ee63fb763353d4bd2e89b0751bc78fcf7dda00bea774
scipy==1.18.1 f55fa87b6c612ecd6b058f167c53231b1d14e412efe361d3d6e38b3631c73218
sentencepiece==0.2.3 cc3189b79c1ffda767f71b04238c27ac746f3b7abc263eab9a41c4cf46aee49e
setuptools==84.2.1 ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2
shellingham==1.5.4 7ecfff8f2fd72616f7481040475a65b2bf8af90a56c89140852d1120324e8686
simpleeval==1.0.8 c9c4ff42879ebf0c05f6562cb81031869948916be343bcc950b81fcc081fe9ce
spandrel==0.4.2 6c93e3ecbeb0e548fd2df45a605472b34c1614287c56b51bb33cdef7ae5235b5
sqlalchemy==2.1.9 449fed5c2caa3b278cc57499d09db001fb3f28dc7f18affc48142aee4dcc0cdf fcff5267a11d865efaff9ffc37ba3c8eab775bb4f4880a957c13dd7e63df5469
sympy==1.14.0 e091cc3e99d2141a0ba2847328f5479b05d94a6635cb96148ccb3f34671bd8f5
tokenizers==0.23.3 376851d22bcf9d650a5c3090bb83e6cf9e895fbf0595369fa4cd43c1f69b5f87
torch==2.8.0+cu128 4354fc05bb79b208d6995a04ca1ceef6a9547b1c4334435574353d381c55087c
torchsde==0.2.6 19bf7ff02eec7e8e46ba1cdb4aa0f9db1c51d492524a16975234b467f7fc463b
torchvision==0.23.0+cu128 9cb3c13997afcb44057ca10d943c6c4cba3068afde0f370965abce9c89fcffa9
tqdm==4.70.1 c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73
trampoline==0.1.2 36cc9a4ff9811843d177fc0e0740efbd7da39eadfe6e50c9e2937cbc06d899d9
transformers==5.24.1 505b39d3e45a3715f3acb81b858eb245ce1a462373b7f99e26f0dcd41ed4cd0f
triton==3.4.0 31c1d84a5c0ec2c0f8e8a072d7fd150cab84a9c239eaddc6706c081bfae4eb04
truststore==0.10.5 9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c
typer==0.29.2 f30731f8ca758368b836b3714872e58e395cef8fcaff918c853b1969ed5274e7
typing-extensions==4.16.0 481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
typing-inspection==0.4.5 bc210535442b39e1bf2805e0c7a17dfd6a4ace760c84c7f7d16245d23a6b1c39
urllib3==2.8.0 0cf3cae568d36aa9576b28dfb35f11328f1cb974ca7647d9475ebb86c75ac6e3
yarl==1.25.1 681c758b0490f9e96b78e5fa8e8dc6e648e9185bb6eaebe73183c33ea0c445f3 c6f117789d22dce188e5754e8bc65b7e6ebf8cb73963b9fa761f672a5883769d
''',
    'darwin': '''
aiohappyeyeballs==2.7.1 9243213661e29250eb41368e5daa826fc017156c3b8a11440826b2e3ed376472
aiohttp==3.14.5 d079c0a0135c36e7beb6f1c88087c8f108dc5891cdd0b5eafa778421bda70ed2 df37b620684e19b5e25724412518ccafc3b1a49cdac706fdbd2f983fad943450 efc21a454892828368b11c2c780de0ff8bc991f73f6b99c6b66e56205470929b
aiosignal==1.4.0 053243f8b92b990551949e63930a839ff0cf0b0ebbe0597b0f3fb19e1a0fe82e
alembic==1.20.1 9970712cfb81ea26c8658d378aaa5b8f6ff9146e5bb111d70497c164016cf598
annotated-doc==0.0.7 6bc31bbbec6dfaaedc1676dbc11dbda96fe22a2b5c400e9ebad113fec44a9dc6
annotated-types==0.8.0 f072f4d804ea359e4eaf198b1af7a8b0943881a87f31bb764f8bf219bb9419e0
anyio==4.16.0 c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026
attrs==26.1.0 c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309
av==19.0.2 b0dff6dfcc6ff9944fbbff15bc4ee2d90a2c1695d493bdea96e86f48823e9feb
blake3==1.0.11 418410e4ebbc9f9d67e8a70651734341a61342a9a319c44fc8781fb9a7710dbc
certifi==2026.11.20 7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f
charset-normalizer==3.5.3 84356c7b7ddf090e3e4692cb99fc820e6189b5f6662ca7e8589f41095cc8efca 92bf85ecec3ad6374ae50d870bd1deb34de12bc1158b5fd09036d4c435c6f58c 96e268b0cbda016ac519513294fcd17032264085b600abaac58b93049477e132
click==8.5.1 8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37
comfy-aimdo==0.6.0 0f71c893f030303dea339fdf6e300414661dadabbb3f03d3e7c5b3c4a632c0fb
comfy-angle==0.1.1 c0af17e17070cf7af5dbd66c51a1b6cca2820c8611e487e7bd398006a1447124
comfy-kitchen==0.2.41 19bdd7f8aaa35c512ef69393038ddca51f030bcabf6a7694fdf1660bcae8c66a
comfyui-embedded-docs==0.5.17 2e8744f0c5c958b36c8af036a0c55425173ab1fde4fdd0b30b0b5a50d7e6f495
comfyui-frontend-package==1.59.6 7564e716da2d1e122612f067bcffda6c3b9bc766f3b9f8c85fc44cf1d9c54f85
comfyui-workflow-templates==0.11.111 770ca4bfe8a6a021024e58c7689715f58281d97d48dab92ec1faa258c35929c3
comfyui-workflow-templates-core==0.3.402 722c47a3f4ab9ed4238c77c71971c370d6087c1cf15efc1e5d70013d66a0c05d
comfyui-workflow-templates-json==0.1.137 0ca5b17c14bfa9e654da3e9456a5b463d216fe0d3e6cb54c4314b32129a8ff82
comfyui-workflow-templates-media-api==0.3.84 c2d6a5999ac39e4f37f47ae231c92557defe5addb2cc6ab5c11410b4d5a2910a
comfyui-workflow-templates-media-assets-01==0.1.48 7733ed12867e95e6b8b39be20bcc73579c28e97e5a44086ffb977cc2c1c78c43
comfyui-workflow-templates-media-assets-02==0.1.34 355252ccac3295c4c39c2e8e920b944a842580e55f231cc406eeb697f77b19f6
comfyui-workflow-templates-media-image==0.3.160 d4a5c5541c7088f6adb1c7da41f5d7c1c14a037eda6a61cd8b4b76c251faaa93
comfyui-workflow-templates-media-other==0.3.229 ce3d98fa9d84b914c335fe5c9bc903cfefbe1932b1bc3cb6baef7f371b4bd435
comfyui-workflow-templates-media-video==0.3.101 6270fd61c8c3931b6f0031abac7d4c90ced624de6c7918bff85b89e6c3d7493c
einops==0.8.2 54058201ac7087911181bfec4af6091bb59380360f069276601256a76af08193
filelock==4.3.1 79e43df8e9fe509cd83a3899a7c186c8077cbbe4d200a1ed3705c2f3bb6bc487
frozenlist==1.8.0 0c18a16eab41e82c295618a77502e17b195883241c563b00f0aa5106fc4eaa0d 78f7b9e5d6f2fdb88cdde9440dc147259b62b9d3b019924def9f6478be254ac1 f833670942247a14eafbb675458b4e61c82e002a148f49e68257b79296e865c4
fsspec==2026.9.0 8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f
h11==0.16.0 63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86
hf-xet==1.8.0 3e8934784425781f0f779b91044df441f3a7af4dab47375d7e3aeaecbb8eecb4
httpcore2==2.16.2 16051ae2a42f776007543f32de9349a317b23d2cbb4e1456b4bac0e88b87419a
httpx2==2.16.2 f05c13aade4c45dbf1c9060647a1058f0acad62398fad96e741269edb33d46f5
huggingface-hub==2.4.0 42ecfd93ede47bdd333daebbf66a32d7bfe2e18752754fe4d2d4f98a0179d801
idna==3.20 ab7ae7122974553370f0bdb919e1a960b2cd1bc1ef0276416d896db81c14582c
jinja2==3.1.6 85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67
kornia==0.9.2 3b0340c196106fbdd4cbcd2186abe02e4f16c76c2b5e1a3c5e219c849fdd18db
kornia-rs==0.2.0 0e17d8c61836e67c9b5d3ca3227a68c06e52c72e737637795177bb0ca4c33031
mako==1.4.3 723296007c870bfd6b3f0c3230dba7198096e5269297ebf5e4eff9e7ffa39d4f
markdown-it-py==4.3.0 7aa1511a46c39138de78d9eba92ce47e63124d8003fc98b3a351909e04239efa
markupsafe==3.0.4 0930db9bdc62d22944e10b066448bb65dc9abe9112880c7cab8da54db4284d5f
mdurl==0.1.2 84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8
mpmath==1.3.0 a0b2b9fe80bbcd81a6647ff13108738cfb482d481d826cc0e02f5b35e5c88d2c
multidict==7.2.1 08ea94663d9e7c25d14d78222f7aee906c472d4837766bec62477c38f6e419dc cb43bb34346155d479acdc5423afccdff79ce1fc66adfcc9de995cbec8a13acf d37773029ba034a2cc970b6eeb67dad3bff9d894393c51f6bb1c6b4f563a032c
networkx==3.7 e3fd2c13a7814cee3746340d8d7f8598a67f16a58bf47fb7f8793fab6efca1b0
numpy==2.5.5 a3856a97e48ed8371c680fb04120b99fbcc29f2076ebe6dc3deb34f77947c5ca b96e9ee49ccbdb5676359f852a4497f7a9c5df6c377d8877f5330d6fd3ff42e4
packaging==26.4 81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2
pillow==13.0.0 fc481f742ccda20e9ed760b8f978dff50f2a4e9bc253ac167fb0a05b0783ef52
propcache==0.5.4 62c60aec739ed00124573cce1178138fd690c7676352d67a37328c1cf51d7468 87a3caecf8095e48dc72f84bfa42e23a848cf410cc9cc13031fba4869b706a21 b28f41fa3b8c6900457f858ec5b03998f3a6d535fbc1bb2edec5961ea05ec429
psutil==7.2.2 1a7b04c10f32cc88ab39cbf606e117fd74721c831c98a27dc04578deb0c16979
pydantic==2.14.4 653a2ad9f6d8858529c77c72717d0ea991d6c6837fe683246b2f4b2bbfc3fadc
pydantic-core==2.50.5 a9bcf23628860d5a90cacdc188ee3b7d0547a38eb985214f03e7002a6ca0e558
pydantic-settings==2.16.3 d1db16a2d34006323a1b42c0640898da58adfbad7ec30baaa9e2b18aafc08999
pygments==2.21.0 2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9
pyopengl==3.1.10 794a943daced39300879e4e47bd94525280685f42dbb5a998d336cfff151d74f
python-dotenv==1.2.4 42269a8a5b3fd54ffa6f3d84b18abed50064717576b4ecf03dc4a55d8aa04fdc
pyyaml==6.0.4 4d30c2f186612bd2f9f07c08a4c96721af59cfc8da3ec7cb27dfa2834e8bb019
regex==2026.11.23 a6edcc425f98f12d87d935db771b8f33b0ad30d3aec6df06346817d4e0ab1626 faebeb70ce2aa7e8a1768fb778174720de0fb0ec7f43fc6e9acda63771341c8f
requests==2.34.2 2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0
rich==15.0.0 33bd4ef74232fb73fe9279a257718407f169c09b78a87ad3d296f548e27de0bb
safetensors==0.8.0 c80201d22cbf405b80647a60ada77bba06c8fba2da2743ba1e89cdcc39a81f25
scipy==1.18.1 7bbf207c4453ce1ad2e00b17313852b33310b83090c2311bdaf97f93c0380d12 e708533e8b2ae2497d65346538a7dcc92814410b25b81432eac66de0f2af8265
sentencepiece==0.2.3 9b39b16b889c9d3be4f00f1a0a4283ee81ad8af745d48023e5ab18c724019c08
setuptools==84.2.1 ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2
shellingham==1.5.4 7ecfff8f2fd72616f7481040475a65b2bf8af90a56c89140852d1120324e8686
simpleeval==1.0.8 c9c4ff42879ebf0c05f6562cb81031869948916be343bcc950b81fcc081fe9ce
spandrel==0.4.2 6c93e3ecbeb0e548fd2df45a605472b34c1614287c56b51bb33cdef7ae5235b5
sqlalchemy==2.1.9 449fed5c2caa3b278cc57499d09db001fb3f28dc7f18affc48142aee4dcc0cdf b142698c27f862694f0d37c17d7e90064f3bbc7606185ce30e58bf347c356fb8
sympy==1.14.0 e091cc3e99d2141a0ba2847328f5479b05d94a6635cb96148ccb3f34671bd8f5
tokenizers==0.23.3 68649e97d5b43c44c031d8d848874a6eecae8f8fe40ea989aa777a5a83aca716
torch==2.8.0 619c2869db3ada2c0105487ba21b5008defcc472d23f8b80ed91ac4a380283b0
torchsde==0.2.6 19bf7ff02eec7e8e46ba1cdb4aa0f9db1c51d492524a16975234b467f7fc463b
torchvision==0.23.0 e0e2c04a91403e8dd3af9756c6a024a1d9c0ed9c0d592a8314ded8f4fe30d440
tqdm==4.70.1 c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73
trampoline==0.1.2 36cc9a4ff9811843d177fc0e0740efbd7da39eadfe6e50c9e2937cbc06d899d9
transformers==5.24.1 505b39d3e45a3715f3acb81b858eb245ce1a462373b7f99e26f0dcd41ed4cd0f
truststore==0.10.5 9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c
typer==0.29.2 f30731f8ca758368b836b3714872e58e395cef8fcaff918c853b1969ed5274e7
typing-extensions==4.16.0 481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
typing-inspection==0.4.5 bc210535442b39e1bf2805e0c7a17dfd6a4ace760c84c7f7d16245d23a6b1c39
urllib3==2.8.0 0cf3cae568d36aa9576b28dfb35f11328f1cb974ca7647d9475ebb86c75ac6e3
yarl==1.25.1 681c758b0490f9e96b78e5fa8e8dc6e648e9185bb6eaebe73183c33ea0c445f3 94d7aa6debf92a1dd14cb5280b083a764169a13cfb23a452111160274ed989f4 e029648f9c951db30e98a7d7ec90835db88ec4b32820efe2a9bdc2287e032eb6
''',
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download(name, sha, destination, maximum):
    digest = hashlib.sha256()
    size = 0
    with build_opener(NoRedirect).open(f'{ROOT}/{sha}/{name}', timeout=120) as response, destination.open('xb') as output:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > maximum:
                raise ValueError(f'{name} is larger than the verified release.')
            output.write(chunk)
            digest.update(chunk)
    if digest.hexdigest() != sha:
        raise ValueError(f'The checksum of {name} does not match the verified release.')


def extract(archive, staging):
    with zipfile.ZipFile(archive) as source:
        for entry in source.infolist():
            p = PurePosixPath(entry.filename)
            if not p.parts or p.parts[0] != SOURCE_FOLDER or '..' in p.parts or '\\' in entry.filename:
                raise ValueError('Unexpected path in the ComfyUI source archive.')
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError('Unexpected link in the ComfyUI source archive.')
        source.extractall(staging)
    result = staging / SOURCE_FOLDER
    if not (result/'main.py').is_file():
        raise ValueError('The extracted archive has no ComfyUI launcher.')
    return result


def main():
    parser = argparse.ArgumentParser(description='Prepare the pinned ComfyUI source and its Python environment.')
    parser.add_argument('--directory', type=Path, default=Path('ComfyUI-0.46.0'))
    parser.add_argument('--source-only', action='store_true', help='Only extract the verified source for a separately managed environment.')
    args = parser.parse_args()
    destination = args.directory.absolute()
    marker = destination / MARKER
    if destination.is_symlink() or (destination.exists() and
            (marker.is_symlink() or not marker.is_file() or marker.read_text() != SOURCE_HASH)):
        raise SystemExit('Choose a new installation folder. The selected directory already exists.')
    if not args.source_only:
        if sys.version_info[:2] != (3, 12):
            raise SystemExit('Run this script with Python 3.12.')
        if sys.platform == 'darwin':
            supported = platform.machine() == 'arm64' and int(platform.mac_ver()[0].split('.')[0]) >= 14
        else:
            libc, version = platform.libc_ver()
            supported = (sys.platform == 'linux' and platform.machine() == 'x86_64' and libc == 'glibc'
                         and tuple(map(int, version.split('.')[:2])) >= (2, 35) and shutil.which('nvidia-smi'))
        if not supported:
            raise SystemExit('Use a supported Linux NVIDIA or Apple Silicon host, or use --source-only for your own environment.')
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        staging = Path(temporary)
        if not destination.exists():
            archive = staging / 'source.zip'
            download('ComfyUI-0.46.0-source.zip', SOURCE_HASH, archive, 100 * 1024**2)
            result = extract(archive, staging)
            (result / MARKER).write_text(SOURCE_HASH)
            result.rename(destination)
        if args.source_only:
            print(f'Verified ComfyUI source: {destination}')
            return
        lock = staging / 'requirements.txt'
        lock.write_text(''.join(f'{package} ' + ' '.join(f'--hash=sha256:{sha}' for sha in accepted) + '\n'
                                for package, *accepted in map(str.split, PACKAGES[sys.platform].strip().splitlines())))
        env = destination / '.venv'
        subprocess.run([sys.executable, '-m', 'venv', str(env)], check=True)
        python = env / 'bin/python'
        install_env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PIP_')}
        install_env['PIP_CONFIG_FILE'] = os.devnull
        subprocess.run([str(python), '-m', 'pip', '--isolated', 'install', '--disable-pip-version-check',
                        '--only-binary=:all:', '--require-hashes', '--index-url', ROOT + ('/pytorch/cu128/' if sys.platform == 'linux' else '/pypi/simple/'), '-r', str(lock)],
                       env=install_env, check=True)
        print(f'Prepared {destination}. In that folder run .venv/bin/python main.py, then select the folder and http://127.0.0.1:8188 in LDS Setup.')


if __name__ == '__main__':
    main()
