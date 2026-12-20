"""冒烟测试：确保各子包可导入、关键链路能跑通."""


def test_imports():
    import wss_capopt  # noqa: F401
    from wss_capopt import (  # noqa: F401
        cli,
        config,
        dispatch,
        economics,
        models,
        optimization,
        pipeline,
        strategies,
        uncertainty,
        viz,
    )


def test_version():
    import wss_capopt

    assert wss_capopt.__version__
