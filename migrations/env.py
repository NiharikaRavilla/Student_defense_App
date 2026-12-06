import os
from pathlib import Path
from alembic import context
from sqlalchemy import engine_from_config, pool
from dotenv import load_dotenv
from backend.db import Base
import backend.voice_models

load_dotenv(Path(__file__).resolve().parents[1]/'.env')
config = context.config
config.set_main_option('sqlalchemy.url', os.getenv('DATABASE_URL', 'sqlite:///./runtime/student-defense.db').replace('%', '%%'))
target_metadata = Base.metadata
from sqlalchemy.engine import make_url
parsed=make_url(config.get_main_option('sqlalchemy.url'))
protected=(Path(__file__).resolve().parents[2]/'Code').resolve()
if parsed.drivername.startswith('sqlite') and parsed.database:
    target=Path(parsed.database).resolve()
    if target==protected or protected in target.parents:
        raise RuntimeError('Migrations cannot target the original Code database.')
if parsed.drivername.startswith('postgresql') and not (parsed.database or '').startswith('student_defense'):
    raise RuntimeError('Migrations require a dedicated student_defense PostgreSQL database.')
Path('runtime').mkdir(exist_ok=True)
if context.is_offline_mode():
    context.configure(url=config.get_main_option('sqlalchemy.url'), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = engine_from_config(config.get_section(config.config_ini_section), prefix='sqlalchemy.', poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
