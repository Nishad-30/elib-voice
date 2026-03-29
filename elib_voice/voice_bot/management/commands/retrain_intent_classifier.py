"""
Management command: python manage.py retrain_intent_classifier

Retrains the intent classifier from the training data in
ai_models/intent_classifier.py and saves the new model.

Run this after adding new intents or training examples.

Options:
  --dry-run   Just print accuracy without saving the model
"""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Retrains the intent classifier and saves the model to disk"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Evaluate accuracy without saving the new model"
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]

        self.stdout.write("Loading training data...")

        from ai_models.intent_classifier import TRAINING_DATA, IntentClassifier
        import random

        total = len(TRAINING_DATA)
        self.stdout.write(f"Training examples: {total}")

        if total < 10:
            self.stdout.write(
                self.style.WARNING("Too few examples to train reliably. Add more training data.")
            )
            return

        # Evaluate with an 80/20 train-test split
        random.shuffle(list(TRAINING_DATA))
        split       = int(total * 0.8)
        train_data  = TRAINING_DATA[:split]
        test_data   = TRAINING_DATA[split:]

        from sklearn.pipeline import Pipeline
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression

        texts_train, labels_train = zip(*train_data)
        texts_test,  labels_test  = zip(*test_data)

        model = Pipeline([
            ("tfidf", TfidfVectorizer(ngram_range=(1, 3), lowercase=True)),
            ("clf",   LogisticRegression(max_iter=500, C=5.0))
        ])
        model.fit(list(texts_train), list(labels_train))

        # Evaluate
        predictions = model.predict(list(texts_test))
        correct     = sum(p == l for p, l in zip(predictions, labels_test))
        accuracy    = correct / len(labels_test) * 100

        self.stdout.write(f"Test accuracy: {accuracy:.1f}% ({correct}/{len(labels_test)})")

        # Show misclassified examples
        misses = [
            (t, actual, pred)
            for t, actual, pred in zip(texts_test, labels_test, predictions)
            if actual != pred
        ]
        if misses:
            self.stdout.write("\nMisclassified:")
            for text, actual, pred in misses[:5]:
                self.stdout.write(
                    self.style.WARNING(f'  "{text}" → expected {actual}, got {pred}')
                )

        if dry_run:
            self.stdout.write(self.style.WARNING("\n--dry-run: model NOT saved."))
            return

        # Retrain on ALL data and save
        clf = IntentClassifier()
        clf._train()

        self.stdout.write(
            self.style.SUCCESS(
                f"\n✓ Intent classifier retrained on {total} examples and saved."
            )
        )
