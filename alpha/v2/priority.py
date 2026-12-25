import itertools

def memberships(x, a, b, c):
    left = max(0, min(1, (b-x)/(b-a)))
    right = max(0, min(1, (x-b)/(c-b)))
    return left, 1-left-right, right

def sugeno(hours, difficulty, estimate, progress, weights=(50,20,10,20)):
    inputs = [
        memberships(hours, 2, 24, 120)[::-1],
        memberships(difficulty, 1, 5, 10),
        memberships(estimate, 1, 4, 12),
        memberships(progress, 0, 50, 100)[::-1],
    ]
    num = den = 0
    for idx in itertools.product(range(3), repeat=4):
        weight = min(m[i] for m, i in zip(inputs, idx))
        num += weight * sum(i * w / 2 for i, w in zip(idx, weights))
        den += weight
    return round(num / den, 1)



def label(score):
    return "Sangat tinggi" if score >= 80 else "Tinggi" if score >= 60 else "Sedang" if score >= 40 else "Rendah"
