"""360° Panorama: describe a place or add photos of it, then look around inside.

A description, up to four photos or both become one 3200 × 1600 panorama, made by
Iris-360 on the user's own ComfyUI. What the plugin registers:

* its workspace routes, and the panoramas it keeps in its own folder;
* the three model files Setup prepares in one click; the graph runs on native
  ComfyUI nodes;
* the completion of its own GPU jobs, one per panorama;
* a pass after each start that lists in the LDS Gallery the panoramas it does not have yet.
"""
__version__ = '1.1.0'


def register(ctx):
    from . import assets, engine, studio
    from .routes import bp

    ctx.app.extensions['panorama_360.context'] = ctx
    assets.register(ctx)
    ctx.register_probe('panorama_360', engine.probe)
    ctx.register_probe('comfyui.panorama_360_missing', assets.missing)
    ctx.register_probe('comfyui.panorama_360_invalid', assets.damaged)
    ctx.register_blueprint(bp, url_prefix='/api/panorama-360')
    ctx.register_request_limit('panorama_360.create', studio.MAX_REQUEST)
    ctx.register_job_handler(engine.JOB_KIND, studio.completed, presentation={
        'title': '360° panorama', 'surface': '360° Panorama', 'engine': 'Iris-360', 'cancel_scope': 'job',
    })
    ctx.register_worker('gallery', studio.catch_up)
