"""Ideogram 4.6 in the LDS Studio: the graphs of ComfyUI's two official templates."""
import pytest

from app.services import ideogram_studio as ideo
from app.services import lora_test_studio as studio
from app.utils.trained_image_workflows import (
    ASSET_SPECS, IDEOGRAM_CAPTION_NODE, REQUIRED_NODES, build_ideogram46_workflow,
    ideogram_dims, ideogram_grid_size)

ASSETS = {slot: spec['filename'] for slot, spec in ASSET_SPECS['ideogram46'].items()}


def build(mode='t2i', **overrides):
    images = overrides.pop('images', ('lds_src.png', 'lds_ref_a.png', 'lds_ref_b.png') if mode == 'edit' else ())
    kwargs = {'snapback_reference': overrides.pop('snapback_reference', 'lds_src_original.png'),
              'mask': overrides.pop('mask', None), 'caption': overrides.pop('caption', None),
              'source_size': overrides.pop('source_size', None), 'canvas': overrides.pop('canvas', None)}
    size = overrides.pop('size', (1152, 1728))
    value = {'mode': mode, **overrides}
    if mode == 'edit' or images:
        value.setdefault('references', [{'id': c * 64} for c in 'abc'[:len(images)]])
    options = ideo.normalize_options(value)
    return build_ideogram46_workflow(assets=ASSETS, prompt='A poster that says "OPEN"', seed=42,
                                     width=size[0], height=size[1], options=options, images=images,
                                     filename_prefix='LDS_test', **kwargs)


def by_class(graph, class_type):
    return [key for key, node in graph.items() if node['class_type'] == class_type]


def assert_links_resolve(graph):
    for node in graph.values():
        for value in node['inputs'].values():
            if isinstance(value, list):
                assert value[0] in graph


def test_text_to_image_matches_the_official_template():
    graph = build()
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    clip = graph['clip']['inputs']
    assert (clip['clip_name'], clip['type']) == ('qwen3vl_8b_int8_convrot.safetensors', 'ideogram4')
    assert graph['unet']['inputs'] == {'unet_name': 'ideogram_4.6_int8_convrot.safetensors',
                                       'weight_dtype': 'default'}
    assert graph['vae']['inputs']['vae_name'] == 'flux2-vae.safetensors'
    # The LoRA only rewrites the prompt: text encoder only, and only for the magic prompt.
    lora = graph['magic_prompt_lora']['inputs']
    assert (lora['strength_model'], lora['strength_clip']) == (0.0, 1.0)
    assert (lora['model'], lora['clip']) == (['unet', 0], ['clip', 0])
    rewrite = graph['magic_prompt']['inputs']
    assert rewrite['clip'] == ['magic_prompt_lora', 1]
    assert (rewrite['seed'], rewrite['max_length'], rewrite['temperature'], rewrite['top_k'],
            rewrite['top_p']) == (42, 8192, 0.7, 20, 0.8)
    assert (rewrite['width'], rewrite['height']) == (1152, 1728)
    assert not [key for key in rewrite if key.startswith('images.')]
    assert graph[IDEOGRAM_CAPTION_NODE] == {'class_type': 'PreviewAny',
                                            'inputs': {'source': ['magic_prompt', 0]}}
    # The caption is encoded by the text encoder WITHOUT the LoRA.
    assert graph['encode']['inputs'] == {'text': [IDEOGRAM_CAPTION_NODE, 0], 'clip': ['clip', 0]}
    users_of_lora = [key for key, node in graph.items()
                     if ['magic_prompt_lora', 0] in node['inputs'].values()
                     or ['magic_prompt_lora', 1] in node['inputs'].values()]
    assert users_of_lora == ['magic_prompt']
    # No CFG, no negative: BasicGuider over the base model.
    assert graph['guider']['inputs'] == {'model': ['unet', 0], 'conditioning': ['encode', 0]}
    assert graph['sampler']['inputs'] == {'sampler_name': 'euler'}
    assert graph['sigmas']['inputs'] == {'steps': 12, 'width': 1152, 'height': 1728,
                                         'mu': 1.25, 'std': 2.25, 'alpha': 0.25}
    assert graph['latent']['class_type'] == 'EmptyFlux2LatentImage'
    assert graph['sample']['inputs'] == {'noise': ['noise', 0], 'guider': ['guider', 0],
                                         'sampler': ['sampler', 0], 'sigmas': ['sigmas', 0],
                                         'latent_image': ['latent', 0]}
    assert graph['decode']['inputs'] == {'samples': ['sample', 0], 'vae': ['vae', 0]}
    assert graph['save']['inputs']['images'] == ['decode', 0]
    assert not by_class(graph, 'Ideogram46Snapback') and not by_class(graph, 'ReferenceMultiLatent')


def test_magic_prompt_off_samples_the_text_as_typed_and_a_replay_samples_its_caption():
    graph = build(magic_prompt=False)
    assert not by_class(graph, 'LoraLoader') and not by_class(graph, 'Ideogram46MagicPrompt')
    assert graph['encode']['inputs'] == {'text': 'A poster that says "OPEN"', 'clip': ['clip', 0]}
    replay = build(caption='{"high_level_description":"a poster"}')
    assert not by_class(replay, 'Ideogram46MagicPrompt')
    assert replay['encode']['inputs']['text'] == '{"high_level_description":"a poster"}'


def test_image_edit_matches_the_official_template():
    graph = build('edit', mask='lds_mask.png', inpaint=False)
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    loads = ['image_1', 'image_2', 'image_3']
    assert [graph[key]['inputs']['image'] for key in loads] == ['lds_src.png', 'lds_ref_a.png', 'lds_ref_b.png']
    reference = graph['reference']['inputs']
    assert graph['reference']['class_type'] == 'ReferenceMultiLatent'
    # Without its VAE the references would be ignored in silence.
    assert reference['vae'] == ['vae', 0]
    assert reference['positive'] == ['encode', 0]
    assert reference['resolution'] == 'keep resolution'
    assert [reference[f'images.image{i}'] for i in range(3)] == [[key, 0] for key in loads]
    # The same pictures in the same order reach the magic prompt, the edited one first.
    rewrite = graph['magic_prompt']['inputs']
    assert [rewrite[f'images.image{i}'] for i in range(1, 4)] == [[key, 0] for key in loads]
    assert rewrite['clip'] == ['magic_prompt_lora', 1]
    assert graph['encode']['inputs']['clip'] == ['clip', 0]
    assert graph['guider']['inputs']['conditioning'] == ['reference', 0]
    assert graph['sample']['inputs']['latent_image'] == ['reference', 2]
    assert not by_class(graph, 'EmptyFlux2LatentImage')
    snap = graph['snapback']['inputs']
    assert snap['image'] == ['decode', 0]
    # The source alone, as it was before the grid, so the Snapback restores its size.
    assert graph['snapback_source']['inputs']['image'] == 'lds_src_original.png'
    assert snap['reference'] == ['snapback_source', 0]
    assert graph['snapback_mask']['inputs'] == {'image': 'lds_mask.png', 'channel': 'red'}
    assert snap['mask'] == ['snapback_mask', 0]
    assert (snap['change_threshold'], snap['blur'], snap['feather'], snap['shade_match']) == (15.0, 8.0, 60.0, True)
    assert graph['save']['inputs']['images'] == ['snapback', 0]


def test_snapback_off_and_resized_references():
    graph = build('edit', snapback=False)
    assert not by_class(graph, 'Ideogram46Snapback')
    assert graph['save']['inputs']['images'] == ['decode', 0]
    resized = build('edit', reference_resolution='resize', snapback_reference='lds_src.png')
    assert resized['snapback']['inputs']['reference'] == ['image_1', 0]
    assert 'snapback_source' not in resized


def test_sizes_stay_on_the_32_pixel_grid():
    # The official template's canvas: Resolution Selector, 2:3, 2 MP, multiple of 32.
    assert ideogram_dims('2:3', 'standard') == (1184, 1760)
    for aspect in ('1:1', '4:3', '3:4', '16:9', '9:16'):
        for tier in ('fast', 'standard', 'hq', 'max'):
            width, height = studio._aspect_dims(aspect, 'ideogram46', tier, 1.0)
            assert width % 32 == height % 32 == 0
    assert ideogram_grid_size(1000, 1500) == (992, 1472)
    # Every Studio format gets its own proportions, whatever list sent it.
    for aspect, (rw, rh) in {'5:4': (5, 4), '4:5': (4, 5), '3:2': (3, 2), '2:3': (2, 3),
                             '16:10': (16, 10), '10:16': (10, 16), '21:9': (21, 9),
                             '9:20': (9, 20), '2:1': (2, 1)}.items():
        width, height = ideogram_dims(aspect, 'standard')
        assert width % 32 == height % 32 == 0
        assert abs(width / height - rw / rh) < 0.05 and abs(width * height - 2 * 1024**2) < 0.08 * 2 * 1024**2
    assert ideogram_dims('not a ratio') == ideogram_dims('1:1')
    width, height = ideogram_grid_size(4000, 3000, 1.0)
    assert width % 32 == height % 32 == 0 and abs(width * height - 1024**2) < 0.1 * 1024**2


@pytest.mark.parametrize('value', [
    {'mode': 'paint'}, {'steps': 0}, {'alpha': 3}, {'sampler': 'not_a_sampler'},
    {'mode': 'edit'},
    {'mode': 'edit', 'references': [{'id': '../x'}]}, {'magic_prompt': 'yes'},
    {'mode': 'edit', 'references': [{'id': 'a' * 64}], 'operation': 'outpaint'},
    {'mode': 'edit', 'references': [{'id': 'a' * 64}], 'operation': 'extend'},
    {'mode': 'edit', 'references': [{'id': 'a' * 64}], 'operation': 'extend', 'extend_left': 8193},
    {'mode': 'edit', 'references': [{'id': 'a' * 64}], 'operation': 'extend', 'extend_left': 12.5},
    {'mode': 'edit', 'references': [{'id': 'a' * 64}], 'operation': 'reframe', 'anchor': 'middle'},
    {'mode': 'edit', 'references': [{'id': 'a' * 64}], 'operation': 'remix', 'remix_strength': 0},
    {'mode': 'edit', 'references': [{'id': 'a' * 64}], 'operation': 'remix', 'remix_reference': 1},
])
def test_invalid_options_are_refused(value):
    with pytest.raises(ValueError):
        ideo.normalize_options(value)


def test_studio_offers_ideogram_and_its_options(client):
    families = client.get('/api/studio/families').json['families']
    assert any(row['id'] == 'ideogram46' for row in families)
    response = client.get('/api/studio/ideogram/options')
    assert response.status_code == 200
    assert response.json['defaults']['steps'] == 12


def test_loras_load_on_the_diffusion_model_and_the_magic_prompt_adapter_stays_alone():
    loras = [{'filename': 'ideogram46/style.safetensors', 'strength': 0.8},
             {'filename': 'ideogram46/detail.safetensors', 'strength': 1.0}]
    options = ideo.normalize_options({'mode': 't2i'})
    graph = build_ideogram46_workflow(assets=ASSETS, prompt='fox', seed=1, width=1024, height=1024,
                                      options=options, loras=loras,
                                      allowed_loras={item['filename'] for item in loras})
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    assert graph['lora_0']['inputs'] == {'model': ['unet', 0], 'lora_name': 'ideogram46/style.safetensors',
                                         'strength_model': 0.8}
    assert graph['lora_1']['inputs']['model'] == ['lora_0', 0]
    assert graph['guider']['inputs']['model'] == ['lora_1', 0]
    # The magic prompt adapter only rewrites: text encoder branch, base model input.
    assert graph['magic_prompt_lora']['inputs']['model'] == ['unet', 0]
    assert graph['encode']['inputs']['clip'] == ['clip', 0]
    with pytest.raises(ValueError):
        build_ideogram46_workflow(assets=ASSETS, prompt='fox', seed=1, width=1024, height=1024,
                                  options=options, loras=loras, allowed_loras=set())


def test_the_caption_keeps_every_trigger_the_magic_prompt_dropped():
    import re
    from app.utils.trained_image_workflows import ensure_ideogram_triggers
    options = ideo.normalize_options({'mode': 't2i'})
    graph = build_ideogram46_workflow(assets=ASSETS, prompt='ohwx, mira, a fox', seed=1, width=1024,
                                      height=1024, options=options, triggers=['ohwx', 'mira'])
    assert_links_resolve(graph)
    assert graph['magic_prompt']['inputs']['prompt'] == 'ohwx, mira, a fox'
    guards = by_class(graph, 'RegexReplace')
    assert len(guards) == 2
    assert graph[IDEOGRAM_CAPTION_NODE]['inputs']['source'] == ['magic_prompt_trigger_1', 0]
    assert graph['magic_prompt_trigger_0']['inputs']['string'] == ['magic_prompt', 0]
    assert graph['encode']['inputs']['text'] == [IDEOGRAM_CAPTION_NODE, 0]

    def run(text):  # what the two nodes do, in graph order (RegexReplace: re.sub, IGNORECASE)
        for key in ('magic_prompt_trigger_0', 'magic_prompt_trigger_1'):
            node = graph[key]['inputs']
            text = re.sub(node['regex_pattern'], node['replace'], text, count=node['count'], flags=re.IGNORECASE)
        return text
    caption = '{"high_level_description":"A fox in snow","compositional_deconstruction":{"elements":[]}}'
    assert run(caption) == ('{"high_level_description":"ohwx, mira, A fox in snow",'
                            '"compositional_deconstruction":{"elements":[]}}')
    kept = '{"high_level_description":"Mira and her ohwx fox","compositional_deconstruction":{}}'
    assert run(kept) == kept
    edit = '{"instruction_caption":{"high_level_instruction":"Make the sky pink"}}'
    assert run(edit) == '{"instruction_caption":{"high_level_instruction":"ohwx, mira, Make the sky pink"}}'
    assert run('a plain caption') == 'ohwx, mira, a plain caption'
    assert ensure_ideogram_triggers(caption, ['ohwx', 'mira']) == run(caption)
    # A replayed caption gets the same guarantee; As typed keeps the injected prompt.
    replay = build_ideogram46_workflow(assets=ASSETS, prompt='x', seed=1, width=1024, height=1024,
                                       options=options, caption=caption, triggers=['ohwx'])
    assert replay['encode']['inputs']['text'].startswith('{"high_level_description":"ohwx, A fox')
    typed = build_ideogram46_workflow(assets=ASSETS, prompt='ohwx, a fox', seed=1, width=1024, height=1024,
                                      options=ideo.normalize_options({'magic_prompt': False}), triggers=['ohwx'])
    assert typed['encode']['inputs']['text'] == 'ohwx, a fox' and not by_class(typed, 'RegexReplace')


def test_a_cell_tests_its_checkpoint_with_the_stacked_loras_and_their_triggers(monkeypatch):
    from app.services import trained_image_models
    monkeypatch.setattr(trained_image_models, 'resolve_family_assets', lambda family, base=None: dict(ASSETS))
    monkeypatch.setattr(studio, '_resolve_lora_abs_path', lambda name: None)
    graph = studio._build_cell_workflow(
        '1', 'ideogram46/mira-000500.safetensors', 0.75, 'a portrait', 7, None,
        {'ideogram46/mira-000500.safetensors'}, width=1024, height=1024, train_type='ideogram46',
        extra_loras=[{'filename': 'ideogram46/style.safetensors', 'strength': 1.0}],
        trigger_word='mira', ideogram_options={'mode': 't2i'})
    assert graph['lora_0']['inputs'] == {'model': ['unet', 0], 'strength_model': 0.75,
                                         'lora_name': 'ideogram46/mira-000500.safetensors'}
    assert graph['lora_1']['inputs']['lora_name'] == 'ideogram46/style.safetensors'
    assert graph['guider']['inputs']['model'] == ['lora_1', 0]
    assert graph['magic_prompt']['inputs']['prompt'] == 'mira, a portrait'
    pattern = graph['magic_prompt_trigger_0']['inputs']['regex_pattern']
    assert 'mira' in pattern


def test_an_ideogram_lora_reads_as_ideogram_never_as_z_image(monkeypatch, tmp_path):
    from app.services import lora_training as lt
    from app.utils.comfyui import family_of_lora
    toolkit = {f'diffusion_model.layers.{i}.{part}.lora_{ab}.weight' for i in range(2) for ab in 'AB'
               for part in ('attention.qkv', 'attention.o', 'feed_forward.w1', 'adaln_modulation')}
    kohya = {'lora_unet_layers_0_attention_o.lora_down.weight', 'lora_unet_layers_0_adaln_modulation.alpha'}
    zimage = {'diffusion_model.layers.0.attention.to_out.0.lora_A.weight',
              'diffusion_model.layers.0.adaLN_modulation.0.lora_A.weight'}
    assert lt._lora_arch_from_keys(toolkit) == 'ideogram46'
    assert lt._lora_arch_from_keys(kohya) == 'ideogram46'
    assert lt._lora_arch_from_keys(zimage) == 'zimage'
    assert lt._family_from_base_model_version('ideogram4') == 'ideogram46'
    assert lt.lora_arch_conflicts('zimage', 'ideogram46') and not lt.lora_arch_conflicts('ideogram46', 'ideogram46')
    assert family_of_lora('ideogram46\\style.safetensors') == 'ideogram46'
    from app.services import comfy_model_paths
    monkeypatch.setattr(lt, '_loras_root', lambda: str(tmp_path))
    monkeypatch.setattr(comfy_model_paths, 'search_roots', lambda kind: [])
    assert lt._lora_family_dirs('ideogram46') == [str(tmp_path / 'ideogram46')]


def test_an_inpaint_regenerates_the_mask_from_the_noised_source_and_pastes_it_back():
    graph = build('edit', mask='lds_mask_1000x1500.png', snapback_reference='lds_src_original.png',
                  source_size=(1000, 1500), denoise=0.6)
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    # The source stays the model's reference, with its VAE.
    assert graph['reference']['inputs']['vae'] == ['vae', 0]
    assert graph['guider']['inputs']['conditioning'] == ['reference', 0]
    # Its own latents start the sampling and are held outside the mask.
    assert graph['inpaint_encode']['inputs'] == {'pixels': ['image_1', 0], 'vae': ['vae', 0]}
    assert graph['inpaint_mask']['inputs'] == {'image': 'lds_mask_1000x1500.png', 'channel': 'red'}
    assert graph['inpaint_latent']['inputs'] == {'samples': ['inpaint_encode', 0], 'mask': ['inpaint_mask', 0]}
    assert graph['sample']['inputs']['latent_image'] == ['inpaint_latent', 0]
    # Force = the low part of the 4.6 schedule.
    assert graph['inpaint_sigmas']['inputs'] == {'sigmas': ['sigmas', 0], 'denoise': 0.6}
    assert graph['sample']['inputs']['sigmas'] == ['inpaint_sigmas', 1]
    # Pasted at the source's size on the source, through the mask times its soft inner edge.
    assert graph['inpaint_source']['inputs']['image'] == 'lds_src_original.png'
    assert graph['inpaint_scale']['inputs'] | {} == {'image': ['decode', 0], 'upscale_method': 'lanczos',
                                                     'width': 1000, 'height': 1500, 'crop': 'disabled'}
    assert graph['inpaint_alpha']['inputs']['operation'] == 'multiply'
    assert graph['inpaint_alpha']['inputs']['source'] == ['inpaint_mask', 0]
    paste = graph['inpaint_paste']['inputs']
    assert (paste['destination'], paste['source'], paste['mask']) == (
        ['inpaint_source', 0], ['inpaint_scale', 0], ['inpaint_alpha', 0])
    assert graph['save']['inputs']['images'] == ['inpaint_paste', 0]
    assert not by_class(graph, 'Ideogram46Snapback')


def test_inpaint_defaults_force_floor_and_the_replays_of_earlier_edits():
    defaults = ideo.normalize_options({'mode': 'edit', 'references': [{'id': 'a' * 64}], 'mask': {'id': 'b' * 64}})
    assert (defaults['inpaint'], defaults['denoise']) == (True, 1.0) and ideo.inpaints(defaults)
    full = build('edit', mask='m.png', source_size=(1152, 1728))
    assert full['inpaint_sigmas']['inputs']['denoise'] == 1.0 and 'inpaint_scale' not in full
    # At least one step always runs: 12 steps at force 0.02 would round to none.
    assert build('edit', mask='m.png', denoise=0.02)['inpaint_sigmas']['inputs']['denoise'] == 1 / 12
    # Without a mask an edit is the whole render with its Snapback; Inpaint off keeps the Snapback mask.
    plain = build('edit')
    assert not by_class(plain, 'SetLatentNoiseMask') and by_class(plain, 'Ideogram46Snapback')
    off = build('edit', mask='m.png', inpaint=False)
    assert not by_class(off, 'SetLatentNoiseMask') and off['snapback']['inputs']['mask'] == ['snapback_mask', 0]
    # A copy stored before Inpaint existed replays its Snapback mask as it ran.
    stored = {key: value for key, value in defaults.items() if key not in ('inpaint', 'denoise')}
    assert ideo.normalize_options(stored)['inpaint'] is False
    assert ideo.comparison_identity(stored) == ['ideogram', 'edit', True, ['a' * 64], 'b' * 64]
    assert ideo.comparison_identity(defaults)[-2:] == ['inpaint', 1.0]
    with pytest.raises(ValueError):
        ideo.normalize_options({'denoise': 0})


EXTEND = {'operation': 'extend', 'extend_left': 256, 'extend_right': 256}


def test_extend_samples_its_new_space_with_the_clean_picture_as_the_reference():
    graph = build('edit', **EXTEND, canvas='lds_canvas_1600x1024.png', mask='lds_mask_1612x1030.png',
                  snapback_reference='lds_canvas_1612x1030.png', source_size=(1612, 1030), size=(1600, 1024))
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    # The clean picture and the references are the model's and the magic prompt's
    # pictures, never the canvas with its new space.
    loads = ['image_1', 'image_2', 'image_3']
    reference = graph['reference']['inputs']
    assert reference['vae'] == ['vae', 0]
    assert [reference[f'images.image{i}'] for i in range(3)] == [[key, 0] for key in loads]
    assert [graph['magic_prompt']['inputs'][f'images.image{i}'] for i in range(1, 4)] == [[key, 0] for key in loads]
    # The canvas's own latents start the sampling and hold outside the mask.
    assert graph['canvas']['inputs'] == {'image': 'lds_canvas_1600x1024.png'}
    assert graph['inpaint_encode']['inputs'] == {'pixels': ['canvas', 0], 'vae': ['vae', 0]}
    assert graph['inpaint_latent']['inputs'] == {'samples': ['inpaint_encode', 0], 'mask': ['inpaint_mask', 0]}
    assert graph['sample']['inputs']['latent_image'] == ['inpaint_latent', 0]
    assert graph['guider']['inputs']['conditioning'] == ['reference', 0]
    # The new space is drawn from scratch: the whole schedule, whatever the inpaint force.
    assert not by_class(graph, 'SplitSigmasDenoise') and graph['sample']['inputs']['sigmas'] == ['sigmas', 0]
    assert build('edit', **EXTEND, denoise=0.3, canvas='c.png', mask='m.png')['sample']['inputs']['sigmas'] == ['sigmas', 0]
    # Pasted on the full-size canvas through the mask: every pixel outside it stays.
    paste = graph['inpaint_paste']['inputs']
    assert graph['inpaint_source']['inputs']['image'] == 'lds_canvas_1612x1030.png'
    assert graph['inpaint_scale']['inputs']['width'] == 1612 and graph['inpaint_scale']['inputs']['height'] == 1030
    assert (paste['destination'], paste['source'], paste['mask']) == (
        ['inpaint_source', 0], ['inpaint_scale', 0], ['inpaint_alpha', 0])
    assert graph['save']['inputs']['images'] == ['inpaint_paste', 0]
    assert not by_class(graph, 'Ideogram46Snapback')
    with pytest.raises(ValueError):
        build('edit', **EXTEND)


def test_extend_canvas_keeps_the_picture_and_masks_its_new_space_with_an_overlap():
    from PIL import Image
    picture = Image.new('RGB', (64, 48))
    picture.putdata([(x * 4, y * 5, (x + y) % 256) for y in range(48) for x in range(64)])
    (size, box) = ideo.extend_layout(picture.size, {'extend_top': 0, 'extend_bottom': 16,
                                                   'extend_left': 32, 'extend_right': 0})
    assert size == (96, 64) and box == (32, 0, 64, 48)
    canvas, mask = ideo.extend_canvas(picture, size, box, overlap=8)
    assert canvas.size == mask.size == (96, 64)
    # The picture's pixels, byte for byte; its edges continue outward.
    assert canvas.crop((32, 0, 96, 48)).tobytes() == picture.tobytes()
    assert canvas.getpixel((0, 10)) == picture.getpixel((0, 10))
    assert canvas.getpixel((50, 63)) == picture.getpixel((18, 47))
    # White on the new space and 8 pixels into the picture along the new sides only.
    assert mask.getpixel((0, 0)) == mask.getpixel((39, 20)) == mask.getpixel((60, 40)) == 255
    assert mask.getpixel((40, 0)) == mask.getpixel((95, 39)) == 0
    with pytest.raises(ValueError):
        ideo.extend_layout((8000, 100), {'extend_top': 0, 'extend_bottom': 0, 'extend_left': 100, 'extend_right': 100})


def test_reframe_fits_the_whole_picture_inside_the_format_and_shrinks_it_for_a_narrower_one():
    # 1:1 to 9:16 at 1 MP: the canvas is narrower than the picture, which shrinks to fit.
    canvas = ideogram_dims('9:16', 'fast')
    assert canvas == (768, 1376)
    assert ideo.reframe_layout((1024, 1024), canvas, 'center') == (0, 304, 768, 768)
    assert ideo.reframe_layout((1024, 1024), canvas, 'top') == (0, 0, 768, 768)
    assert ideo.reframe_layout((1024, 1024), canvas, 'bottom-right') == (0, 608, 768, 768)
    # A wider format keeps the height and draws the sides.
    assert ideo.reframe_layout((1000, 1500), (1920, 1088), 'left') == (0, 0, 725, 1088)
    with pytest.raises(ValueError):
        ideo.reframe_layout((1024, 1024), (1440, 1440), 'center')
    graph = build('edit', operation='reframe', anchor='top', canvas='lds_canvas_768x1376.png',
                  mask='lds_mask_768x1376.png', snapback_reference='lds_canvas_768x1376.png',
                  source_size=(768, 1376), size=(768, 1376))
    assert graph['inpaint_encode']['inputs']['pixels'] == ['canvas', 0]
    # Sampled at the canvas's own size: pasted on the very canvas, nothing scaled.
    assert 'inpaint_scale' not in graph and 'inpaint_source' not in graph
    assert graph['inpaint_paste']['inputs']['destination'] == ['canvas', 0]
    assert graph['sigmas']['inputs']['width'] == 768 and graph['sigmas']['inputs']['height'] == 1376


def test_remix_noises_the_whole_picture_to_its_strength_without_the_picture_as_reference():
    graph = build('edit', operation='remix', remix_strength=0.5, source_size=(1000, 1500), size=(992, 1472))
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    # The picture only starts the sampling: no reference, the magic prompt writes a
    # text-to-image caption for the picture's shape.
    assert not by_class(graph, 'ReferenceMultiLatent') and graph['guider']['inputs']['conditioning'] == ['encode', 0]
    rewrite = graph['magic_prompt']['inputs']
    assert not [key for key in rewrite if key.startswith('images.')]
    assert (rewrite['width'], rewrite['height']) == (992, 1472)
    assert graph['remix_encode']['inputs'] == {'pixels': ['image_1', 0], 'vae': ['vae', 0]}
    assert graph['sample']['inputs']['latent_image'] == ['remix_encode', 0]
    assert graph['remix_sigmas']['inputs'] == {'sigmas': ['sigmas', 0], 'denoise': 0.5}
    assert graph['sample']['inputs']['sigmas'] == ['remix_sigmas', 1]
    # The result keeps the picture's size, with no Snapback.
    assert graph['remix_scale']['inputs']['width'] == 1000 and graph['remix_scale']['inputs']['height'] == 1500
    assert graph['save']['inputs']['images'] == ['remix_scale', 0] and not by_class(graph, 'Ideogram46Snapback')
    anchored = build('edit', operation='remix', remix_reference=True, remix_strength=0.02)
    assert anchored['reference']['inputs']['images.image0'] == ['image_1', 0]
    assert anchored['magic_prompt']['inputs']['images.image1'] == ['image_1', 0]
    assert anchored['remix_sigmas']['inputs']['denoise'] == 1 / 12


def test_text_to_image_reads_its_references_on_an_empty_canvas():
    graph = build('t2i', images=('lds_ref_a.png', 'lds_ref_b.png'))
    assert_links_resolve(graph)
    reference = graph['reference']['inputs']
    # Without its VAE the references would be ignored in silence.
    assert reference['vae'] == ['vae', 0] and reference['positive'] == ['encode', 0]
    assert [reference[f'images.image{i}'] for i in range(2)] == [['image_1', 0], ['image_2', 0]]
    rewrite = graph['magic_prompt']['inputs']
    assert [rewrite[f'images.image{i}'] for i in (1, 2)] == [['image_1', 0], ['image_2', 0]]
    assert graph['guider']['inputs']['conditioning'] == ['reference', 0]
    # The canvas of the format, never a reference's size.
    assert graph['latent']['inputs'] == {'width': 1152, 'height': 1728, 'batch_size': 1}
    assert graph['sample']['inputs']['latent_image'] == ['latent', 0]
    assert not by_class(graph, 'Ideogram46Snapback') and not by_class(graph, 'SetLatentNoiseMask')
    assert graph['save']['inputs']['images'] == ['decode', 0]


def test_earlier_cells_replay_as_they_ran_and_the_operations_enter_their_identity():
    stored = {'mode': 'edit', 'magic_prompt': True, 'references': [{'id': 'a' * 64}], 'mask': {'id': 'b' * 64},
              'inpaint': True, 'denoise': 0.8, 'snapback': True}
    options = ideo.normalize_options(stored)
    assert options['operation'] == 'edit' and ideo.inpaints(options) and not ideo.fills(options)
    # A copy stored before the operations: every key of its time, none of the new ones.
    new_keys = {'operation', 'anchor', 'remix_strength', 'remix_reference', *ideo.EXTEND_SIDES}
    legacy = {key: value for key, value in options.items() if key not in new_keys}
    assert ideo.normalize_options(legacy) == options
    assert ideo.comparison_identity(legacy) == ideo.comparison_identity(options) == [
        'ideogram', 'edit', True, ['a' * 64], 'b' * 64, 'inpaint', 0.8]
    assert ideo.fingerprint(legacy, 'p', 1, 1024, 1024) == ideo.fingerprint(options, 'p', 1, 1024, 1024)
    t2i = ideo.normalize_options({'mode': 't2i', 'operation': 'remix'})
    assert t2i['operation'] == 'edit' and ideo.comparison_identity(t2i) == ['ideogram', 't2i', True, [], None]
    extend = ideo.normalize_options({**stored, **EXTEND})
    assert extend['mask'] is None and ideo.fills(extend) and not ideo.inpaints(extend)
    assert ideo.comparison_identity(extend)[-2:] == ['extend', [0, 0, 256, 256]]
    remix = ideo.normalize_options({**stored, 'operation': 'remix'})
    assert (remix['remix_strength'], remix['remix_reference']) == (0.6, False)
    assert ideo.fingerprint(remix, 'p', 1, 1024, 1024) != ideo.fingerprint(options, 'p', 1, 1024, 1024)


def test_extend_and_reframe_stage_their_canvas_and_keep_every_pixel_outside_the_mask(monkeypatch, tmp_path):
    from PIL import Image, ImageChops
    from app import config as cfg
    from app.services import studio_pictures
    monkeypatch.setattr(cfg, 'data_dir', lambda: tmp_path / 'data')
    monkeypatch.setattr(cfg, 'comfyui_dir', lambda kind: str(tmp_path / 'input'))
    (tmp_path / 'input').mkdir()
    picture = Image.new('RGB', (1000, 700))
    picture.putdata([((x * 7) % 256, (y * 3) % 256, (x ^ y) % 256) for y in range(700) for x in range(1000)])
    import io
    buffer = io.BytesIO()
    picture.save(buffer, 'PNG')
    picture_id = studio_pictures.import_picture('local', buffer.getvalue())['id']
    options = ideo.normalize_options({'mode': 'edit', 'references': [{'id': picture_id}], **EXTEND}, 'local')
    staged = ideo.staged_pictures('local', options)
    assert staged['source_size'] == (1512, 700) and (staged['width'], staged['height']) == (1504, 672)
    full = Image.open(tmp_path / 'input' / staged['snapback_reference'])
    mask = Image.open(tmp_path / 'input' / staged['mask']).convert('L')
    assert full.size == mask.size == (1512, 700)
    assert Image.open(tmp_path / 'input' / staged['canvas']).size == (1504, 672)
    assert full.crop((256, 0, 1256, 700)).tobytes() == picture.tobytes()
    overlap = ideo.extend_overlap((1512, 700))
    assert mask.crop((256 + overlap, 0, 1256 - overlap, 700)).getextrema() == (0, 0)
    assert mask.crop((0, 0, 256 + overlap, 700)).getextrema() == (255, 255)
    # The clean picture is the reference, at its grid size.
    assert Image.open(tmp_path / 'input' / staged['images'][0]).size == (992, 672)
    reframe = ideo.normalize_options({'mode': 'edit', 'references': [{'id': picture_id}],
                                      'operation': 'reframe', 'anchor': 'left'}, 'local')
    staged = ideo.staged_pictures('local', reframe, (1088, 1920))
    assert staged['source_size'] == (1088, 1920) and staged['canvas'] == staged['snapback_reference']
    canvas = Image.open(tmp_path / 'input' / staged['canvas'])
    shrunk = picture.resize((1088, 762), Image.Resampling.LANCZOS)
    top = (1920 - 762) // 2
    assert ImageChops.difference(canvas.crop((0, top, 1088, top + 762)), shrunk).getbbox() is None



def test_extend_and_reframe_need_their_own_prompt_never_a_default(client, monkeypatch):
    """Extend and Reframe open on an empty prompt (a leftover "Change ..." request was
    painted in the new space). Left empty, the magic prompt invents an edit and the new
    space repeats the subject: the run is refused, never sent with the portrait prompt."""
    from app.models import LoraTestImage
    from app.services import lora_test_studio as lts
    monkeypatch.setattr('app.capabilities.probe_comfyui', lambda: {'ok': True, 'status': 'ok', 'detail': '', 'hint': ''})
    monkeypatch.setattr(lts, 'gpu_busy_reason', lambda: None)
    monkeypatch.setattr(lts, '_active_run_count', lambda *a: 0)
    monkeypatch.setattr(lts, '_require_family_bases', lambda family: ['base.safetensors'])
    monkeypatch.setattr(lts, '_target_node_classes', lambda: None)
    monkeypatch.setattr(lts, '_preflight_run', lambda *a, **k: None)
    monkeypatch.setattr(lts, '_build_cell_workflow', lambda *a, **k: {'1': {}})
    monkeypatch.setattr(lts.queue_manager, 'add_job', lambda **k: None)
    monkeypatch.setattr(lts, '_ideogram_run_options', lambda user, family, value: ideo.normalize_options(value))
    stored = {'mode': 'edit', 'references': [{'id': 'a' * 64}]}
    body = {'base_only': True, 'family': 'ideogram46', 'z_model': 'base.safetensors', 'seed': 7, 'aspects': ['1:1']}
    for operation in ('extend', 'reframe'):
        options = {**stored, **EXTEND, 'operation': operation}
        refused = client.post('/api/studio/run', json={**body, 'ideogram_options': options})
        assert refused.status_code == 400
        assert 'describe what fills the new space' in refused.get_json()['error']
        run = client.post('/api/studio/run', json={**body, 'ideogram_options': options, 'prompt': 'a quiet street'})
        assert run.status_code == 200, run.get_json()
        with client.application.app_context():
            cells = LoraTestImage.query.filter_by(run_id=run.get_json()['run_id']).all()
            assert [c.prompt for c in cells] == ['a quiet street']
            for cell in cells:
                cell.status = 'cancelled'
            from app.extensions import db
            db.session.commit()
    # The other modes keep their own message.
    for options in ({'mode': 't2i'}, {**stored, 'operation': 'edit'}, {**stored, 'operation': 'remix'}):
        refused = client.post('/api/studio/run', json={**body, 'ideogram_options': options})
        assert refused.status_code == 400
        assert 'enter a prompt' in refused.get_json()['error']


def test_single_lora_fill_never_substitutes_the_dataset_portrait(client, monkeypatch):
    """Selecting just one LoRA uses the dataset route, not the comparison route."""
    from app.models import LoraTestImage

    checkpoint = 'ideogram46/mira-000500.safetensors'
    monkeypatch.setattr('app.capabilities.probe_comfyui', lambda: {'ok': True, 'status': 'ok'})
    monkeypatch.setattr('app.services.studio_pictures.reference_path', lambda *args: None)
    monkeypatch.setattr(studio, '_pool_for_family', lambda family: (
        [{'filename': checkpoint}] if family == 'ideogram46' else []))
    monkeypatch.setattr(studio, '_resolve_lora_abs_path', lambda name: None)
    monkeypatch.setattr(studio, 'gpu_busy_reason', lambda: None)
    monkeypatch.setattr(studio, '_active_run_count', lambda *args: 0)
    monkeypatch.setattr(studio, '_require_family_bases', lambda family: ['base.safetensors'])
    monkeypatch.setattr(studio, '_target_node_classes', lambda: None)
    monkeypatch.setattr(studio, '_preflight_checkpoint_arch', lambda *args: None)
    monkeypatch.setattr(studio, '_preflight_run', lambda *args, **kwargs: None)
    monkeypatch.setattr(studio, '_build_cell_workflow', lambda *args, **kwargs: {'1': {}})
    monkeypatch.setattr(studio.queue_manager, 'add_job', lambda **kwargs: None)
    dataset = client.post('/api/dataset/create', json={'name': 'Mira', 'trigger_word': 'mira'}).get_json()
    url = f"/api/dataset/{dataset['id']}/lora-test/run"
    body = {'checkpoints': [checkpoint], 'strengths': [1.0], 'aspects': ['1:1'], 'z_models': ['base.safetensors']}
    options = {'mode': 'edit', 'references': [{'id': 'a' * 64}], **EXTEND}
    for operation in ('extend', 'reframe'):
        body['ideogram_options'] = {**options, 'operation': operation}
        refused = client.post(url, json={**body, 'prompt': '   ', 'prompts': ['  ']})
        assert refused.status_code == 400, refused.get_json()
        assert 'describe what fills the new space' in refused.get_json()['error']
    accepted = client.post(url, json={**body, 'prompts': ['a quiet street']})
    assert accepted.status_code == 200, accepted.get_json()
    with client.application.app_context():
        assert [c.prompt for c in LoraTestImage.query.filter_by(dataset_id=dataset['id'])] == ['a quiet street']
