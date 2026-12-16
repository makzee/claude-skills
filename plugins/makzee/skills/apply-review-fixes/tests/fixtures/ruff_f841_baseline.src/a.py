def compute(a, b=0):
    return a + b


def f(a):
    x = compute(a)
    y = compute(a + 1)
    return a
