"""Small temporal CNN trained only on frozen external-model probabilities."""

import copy

import numpy as np

from research.common import macro_f1, probabilities, segments


def create_tcn(input_features, hidden=32):
    from torch import nn

    layers = [nn.Conv1d(input_features, hidden, 1), nn.ReLU()]
    for dilation in [1, 2, 4]:
        layers.extend([nn.Conv1d(hidden, hidden, 3, dilation=dilation, padding=dilation),
                       nn.ReLU(), nn.Dropout(0.15)])
    layers.append(nn.Conv1d(hidden, 5, 1))
    return nn.Sequential(*layers)


def predict_tcn(model, values, frame, device):
    import torch

    model.eval()
    output = np.empty((len(values), 5), dtype=np.float64)
    with torch.inference_mode():
        for start, end in segments(frame):
            tensor = torch.tensor(values[start:end].T[None], dtype=torch.float32, device=device)
            output[start:end] = model(tensor).softmax(dim=1)[0].T.cpu().numpy()
    return probabilities(output)


def fit_tcn(train_values, train_frame, validation_values, validation_frame, device, epochs=25):
    import torch
    from torch import nn

    torch.manual_seed(42)
    generator = np.random.default_rng(42)
    model = create_tcn(train_values.shape[1]).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.001, weight_decay=0.01)
    labels = train_frame.true_label.to_numpy(dtype=int)
    counts = np.bincount(labels, minlength=5)
    if (counts == 0).any():
        raise ValueError('TCN training needs all five stages')
    weights = torch.tensor(len(labels) / (5 * counts), dtype=torch.float32, device=device)
    criterion = nn.CrossEntropyLoss(weight=weights)
    best_score = -1.0
    best_state = None
    history = []
    training_segments = segments(train_frame)
    for epoch in range(epochs):
        model.train()
        losses = []
        for index in generator.permutation(len(training_segments)):
            start, end = training_segments[index]
            for offset in range(start, end, 256):
                left, right = max(start, offset - 7), min(end, offset + 256 + 7)
                tensor = torch.tensor(train_values[left:right].T[None], dtype=torch.float32, device=device)
                target = torch.tensor(labels[offset:min(end, offset + 256)], dtype=torch.long, device=device)
                optimizer.zero_grad(set_to_none=True)
                logits = model(tensor)[0, :, offset - left:offset - left + len(target)].T
                loss = criterion(logits, target)
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 1)
                optimizer.step()
                losses.append(float(loss.detach().cpu()))
        validation = predict_tcn(model, validation_values, validation_frame, device)
        score = macro_f1(validation_frame.true_label, validation.argmax(axis=1))
        history.append({'epoch': epoch + 1, 'loss': float(np.mean(losses)), 'selection_macro_f1': score})
        if score > best_score:
            best_score = score
            best_state = copy.deepcopy(model.state_dict())
        if len(history) >= 7 and max(row['selection_macro_f1'] for row in history[-6:]) < best_score:
            break
    model.load_state_dict(best_state)
    model.eval()
    return model, history
