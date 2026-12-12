"""A Krea 2 Turbo Studio refusal names where Setup installs the missing model
files and the Setup action that does it, instead of the workflow's own default
name under models/unet (LDS Cloud trial, 2026-12-12)."""
from app.routes._common import _studio_missing_response
from app.services.lora_test_studio import StudioAssetsMissing


def test_missing_krea_files_point_at_setup_where_it_installs_them(app):
    refusal = StudioAssetsMissing('krea', [
        {'path': 'models/unet/Krea/krea2_turbo_fp8.safetensors', 'kind': 'diffusion model'},
        {'path': 'models/text_encoders/qwen3vl_4b_fp8_scaled.safetensors', 'kind': 'text encoder'},
        {'path': 'models/vae/qwen_image_vae.safetensors', 'kind': 'VAE'},
        {'path': 'models/loras/krea/mine.safetensors', 'kind': 'LoRA'}], [])
    with app.test_request_context():
        response, status = _studio_missing_response(refusal)
    body = response.get_json()
    files = body['studio_missing']['files']
    assert status == 409
    assert [f['path'] for f in files] == [
        'models/diffusion_models/krea/krea2_turbo_fp8_scaled.safetensors',
        'models/text_encoders/qwen3vl_4b_fp8_scaled.safetensors',
        'models/vae/qwen_image_vae.safetensors',
        'models/loras/krea/mine.safetensors']
    assert [f.get('setup_action') for f in files] == ['krea_model', 'krea_text_encoder', 'krea_vae', None]
    assert 'Setup installs them' in body['error'] and 'Install Krea 2 Edit' in body['error']
