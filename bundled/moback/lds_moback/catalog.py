"""Immutable upstream revisions and file identities for the ComfyUI single-file loaders."""
from dataclasses import dataclass
from pathlib import PurePosixPath

TURBO = 'ShaoDingBao/MoBack-Turbo/resolve/db009200b43b73fb2fa7b4854a43a472d36bd99d'
QWEN = 'Qwen/Qwen3-VL-8B-Instruct/resolve/0c351dd01ed87e9c1b53cbc748cba10e6187ff3b'
WAN = 'Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/d6258323e18f14c60d37899da97ca555f3118259'
FOLDERS = {TURBO: ('moback', 'MoBack-Turbo'), QWEN: ('text_encoders', 'Qwen3-VL-8B-Instruct'),
           WAN: ('vae',)}


@dataclass(frozen=True)
class Weight:
    repo: str
    path: str
    size: int
    sha: str

    @property
    def name(self):
        return PurePosixPath(self.path).name

    @property
    def dest(self):
        return (*FOLDERS[self.repo], self.name)

    @property
    def url(self):
        return f'https://huggingface.co/{self.repo}/{self.path}'

    def spec(self):
        return {'url': self.url, 'dest': self.dest, 'expected_bytes': self.size, 'sha256': self.sha,
                'min_bytes': self.size // 2, 'license_url': self.url.split('/resolve/')[0]}


FILES = (
    Weight(TURBO, 'comfyui/moback_turbo_high_bf16.safetensors', 30_674_771_448,
           'd8263595e1fa9b71883bf6378d794e529b71caaca4f4c81efb17fd3c62735b73'),
    Weight(TURBO, 'comfyui/moback_turbo_high_fp8_e4m3fn_scaled.safetensors', 16_623_889_464,
           'ed83d872dfcbe39ab8466db2d5b4450ecfa97bda5a011cf3aeeaa521a24d5793'),
    Weight(TURBO, 'comfyui/moback_turbo_low_bf16.safetensors', 30_674_771_448,
           '7818241a9770009f3fd5895f7c60c0a4068558a073ae87486386a19b8771a8e1'),
    Weight(TURBO, 'comfyui/moback_turbo_low_fp8_e4m3fn_scaled.safetensors', 16_623_889_464,
           '615136eae2c269673db867f83ac71ba2bae995f0506a12ec677864daee1182e6'),
    Weight(TURBO, 'query_contract.json', 767,
           '8c9c0006790303a956f6f4c435e1378a570b7e290239d2d270a292b4d2e84570'),
    Weight(TURBO, 'query_ema.safetensors', 845_283_240,
           '653b3dc97da9524be2cd3592127c5b8632890243be210d1ee82d68c9ef4afe09'),
    Weight(QWEN, 'chat_template.json', 5_499,
           '5c72a170d2a4a1a3bc5adad2e689ae28138a9700e5b8c96c0266331e86c0acce'),
    Weight(QWEN, 'config.json', 1_474,
           '5cd452860dc1e9c29dd71cc3cef7f39b338b7a40793f7a260655c2d3568f3661'),
    Weight(QWEN, 'generation_config.json', 269,
           '8469742d1fce0de951c8909b26a2c0c0d8490837ce476efb114da9e0cefc4d44'),
    Weight(QWEN, 'merges.txt', 1_671_839,
           '599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3'),
    Weight(QWEN, 'model-00001-of-00004.safetensors', 4_902_275_944,
           'd5d0aef0eb170fc7453a296c43c0849a56f510555d3588e4fd662bb35490aefa'),
    Weight(QWEN, 'model-00002-of-00004.safetensors', 4_915_962_496,
           '8be88fb5501e4d5719a6d4cc212e6a13480330e74f3e8c77daa1a68f199106b5'),
    Weight(QWEN, 'model-00003-of-00004.safetensors', 4_999_831_048,
           '83de00eafe6e0d57ccd009dbcf71c9974d74df2f016c27afb7e95aafd16b2192'),
    Weight(QWEN, 'model-00004-of-00004.safetensors', 2_716_270_024,
           '0a88b98e9f96270973f567e6a2c103ede6ccdf915ca3075e21c755604d0377a5'),
    Weight(QWEN, 'model.safetensors.index.json', 67_759,
           '520b2e05079402e9468a8701d03d1154d14b2599593afb6effa7fb60c1bff070'),
    Weight(QWEN, 'preprocessor_config.json', 390,
           '27225450ac9c6529872ee1924fcb0962ff5634834f817040f444118116f4e516'),
    Weight(QWEN, 'tokenizer.json', 7_032_403,
           'a5d85b6dcc535e6b93115a9ef287e6132fdbf30270da6218194ba742261173c7'),
    Weight(QWEN, 'tokenizer_config.json', 10_868,
           'c2da771801886ad9ae98181793ffd3dfb7f1af30f6f7c6a4e15d7dbba52e2399'),
    Weight(QWEN, 'video_preprocessor_config.json', 385,
           '7768af27c1fafa9cc9011c1dc20067e03f8915e03b63504550e11d5066986d13'),
    Weight(QWEN, 'vocab.json', 2_776_833,
           'ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910'),
    Weight(WAN, 'split_files/vae/wan_2.1_vae.safetensors', 253_815_318,
           '2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b'),
)

SUPPORT = tuple(item for item in FILES if not item.name.endswith('.safetensors'))
DOWNLOADS = {
    'moback_query': tuple(item for item in FILES if item.name == 'query_ema.safetensors'),
    'moback_qwen': tuple(item for item in FILES if item.repo == QWEN and item.name.endswith('.safetensors')),
    'moback_vae': tuple(item for item in FILES if item.repo == WAN),
}
for item in FILES:
    if item.path.startswith('comfyui/'):
        branch, precision = item.name.split('.')[0].split('_')[2:4]
        DOWNLOADS[f'moback_{branch}_{precision}'] = (item,)
