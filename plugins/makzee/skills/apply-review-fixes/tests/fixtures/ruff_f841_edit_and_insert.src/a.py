def compute(a, b=0):
    return a + b


def f(a):
    b = a * 2
    x = compute(a, b)
    y = compute(a + 1)
    return a
