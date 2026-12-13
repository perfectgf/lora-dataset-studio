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
              'mask': overrides.pop('mask', None), 'caption': overrides.pop('caption', None)}
    value = {'mode': mode, **overrides}
    if mode == 'edit':
        value.setdefault('references', [{'id': c * 64} for c in 'abc'[:len(images)]])
    options = ideo.normalize_options(value)
    return build_ideogram46_workflow(assets=ASSETS, prompt='A poster that says "OPEN"', seed=42,
                                     width=1152, height=1728, options=options, images=images,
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
    graph = build('edit', mask='lds_mask.png')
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
    {'mode': 't2i', 'references': [{'id': 'a' * 64}]}, {'mode': 'edit'},
    {'mode': 'edit', 'references': [{'id': '../x'}]}, {'magic_prompt': 'yes'},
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
