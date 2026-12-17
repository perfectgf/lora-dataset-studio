"""MoBack-Turbo for LDS Studio."""


def register(ctx):
    from . import assets, media, workflow
    from .routes import blueprint
    from .studio import Studio

    studio = Studio(ctx)
    assets.register(ctx)
    ctx.register_blueprint(blueprint(studio))
    ctx.register_request_limit('moback.upload', media.MAX_CLIP + 1024 ** 2)
    ctx.register_request_limit('moback.start', 3 * media.MAX_IMAGE + 1024 ** 2)
    ctx.register_job_handler(workflow.JOB_KIND, studio.completed, presentation={
        'title': 'Replace video background', 'surface': 'MoBack', 'engine': 'MoBack-Turbo',
        'cancel_scope': 'job',
    })
