from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.agent import models as agent_models  # noqa: F401  (register tables)
from app.alerts import models as alert_models  # noqa: F401
from app.auth import models as auth_models  # noqa: F401
from app.core.config import get_settings
from app.core.db import Base
from app.forecast import models as forecast_models  # noqa: F401
from app.fundamentals import models as fundamentals_models  # noqa: F401
from app.market import models as market_models  # noqa: F401
from app.notifications import models as notification_models  # noqa: F401
from app.portfolio import models as portfolio_models  # noqa: F401
from app.reports import models as report_models  # noqa: F401

config = context.config
config.set_main_option("sqlalchemy.url", get_settings().database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
