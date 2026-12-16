def compute(a, b=0):
    return a + b


def f(a):
    try:
        x = compute(a)
        y = compute(a + 1)
    except OSError:
        pass
    return a
