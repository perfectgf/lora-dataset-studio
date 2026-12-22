def register_blueprints(app, csrf):
    from importlib import import_module
    for name in ('settings', 'datasets', 'training', 'studio', 'setup', 'setup_state',
                 'ollama', 'local_llm', 'backup', 'bank', 'system', 'extensions',
                 'usage_statistics'):
        try:
            mod = import_module(f'app.routes.{name}')
        except ImportError:
            continue  # blueprint not built yet (earlier phases)
        app.register_blueprint(mod.bp)
    # Imported outright: a broken LDS Cloud fails the boot instead of losing its API.
    from .lds_cloud import bp as lds_cloud_bp
    app.register_blueprint(lds_cloud_bp)
    from .lds_cloud_work import bp as lds_cloud_work_bp
    app.register_blueprint(lds_cloud_work_bp)
    from .cloud_machine import bp as cloud_machine_bp
    app.register_blueprint(cloud_machine_bp)
    from ..plugins.routes import bp as plugins_bp
    app.register_blueprint(plugins_bp)
    from ..plugins.store.member_previews import bp as member_previews_bp
    app.register_blueprint(member_previews_bp)
