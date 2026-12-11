from django.db import migrations, models


EXERCISES = [
    {
        "slug": "for-loop-counting",
        "title": "Count with a for loop",
        "topic": "For loops",
        "difficulty": "BEGINNER",
        "exercise_type": "CODE",
        "description": "Read n and print every integer from 1 through n, one per line, using a for loop.",
        "recall_topic": "Variables and output",
        "previous_topic_recall_code": 'int count = 3;\nprintf("%d\\n", count);',
        "locked_prefix": '#include <stdio.h>\n\nint main(void) {\n    int n = 0;\n    if (scanf("%d", &n) != 1) return 0;\n',
        "starter_code": "    /* Print 1 through n, one number per line, using a for loop. */\n",
        "locked_suffix": "    return 0;\n}\n",
        "hints": ["Start the counter at 1.", "Keep looping while the counter is at most n."],
        "hidden_test_cases": [
            {"stdin": "5\n", "stdout": "1\n2\n3\n4\n5\n"},
            {"stdin": "1\n", "stdout": "1\n"},
        ],
        "position": 1,
    },
    {
        "slug": "while-loop-sum",
        "title": "Sum with a while loop",
        "topic": "While loops",
        "difficulty": "BEGINNER",
        "exercise_type": "CODE",
        "description": "Read n and print the sum of all integers from 1 through n using a while loop.",
        "recall_topic": "Accumulating a total",
        "previous_topic_recall_code": "int total = 0;\ntotal += 4;",
        "locked_prefix": '#include <stdio.h>\n\nint main(void) {\n    int n = 0;\n    if (scanf("%d", &n) != 1) return 0;\n',
        "starter_code": "    /* Use a while loop to add 1 through n, then print the sum. */\n",
        "locked_suffix": "    return 0;\n}\n",
        "hints": ["Initialize the sum to zero and the counter to one.", "Make sure the counter changes during each iteration."],
        "hidden_test_cases": [
            {"stdin": "5\n", "stdout": "15\n"},
            {"stdin": "1\n", "stdout": "1\n"},
        ],
        "position": 2,
    },
    {
        "slug": "nested-loop-rectangle",
        "title": "Draw a rectangle",
        "topic": "Nested loops",
        "difficulty": "EASY",
        "exercise_type": "CODE",
        "description": "Read a row count and column count, then print a rectangle of asterisks using nested loops.",
        "recall_topic": "Single-loop repetition",
        "previous_topic_recall_code": "for (int i = 0; i < 3; i++) {\n    puts(\"*\");\n}",
        "locked_prefix": '#include <stdio.h>\n\nint main(void) {\n    int rows = 0, columns = 0;\n    if (scanf("%d %d", &rows, &columns) != 2) return 0;\n',
        "starter_code": "    /* Use nested loops to print rows lines of columns asterisks. */\n",
        "locked_suffix": "    return 0;\n}\n",
        "hints": ["Use one loop for rows and another for columns.", "Print a newline after each row, not after each asterisk."],
        "hidden_test_cases": [
            {"stdin": "2 3\n", "stdout": "***\n***\n"},
            {"stdin": "1 4\n", "stdout": "****\n"},
        ],
        "position": 3,
    },
    {
        "slug": "fix-the-loop-bound",
        "title": "Find the off-by-one bug",
        "topic": "Loop debugging",
        "difficulty": "EASY",
        "exercise_type": "BUG_HUNT",
        "description": "Read n and print 1 through n. The loop stops one number too early; find and fix the off-by-one bug.",
        "recall_topic": "For-loop boundaries",
        "previous_topic_recall_code": "for (int i = 1; i <= 5; i++) {\n    printf(\"%d\\n\", i);\n}",
        "locked_prefix": '#include <stdio.h>\n\nint main(void) {\n    int n = 0;\n    if (scanf("%d", &n) != 1) return 0;\n',
        "starter_code": '    for (int i = 1; i < n; i++) {\n        printf("%d\\n", i);\n    }\n',
        "locked_suffix": "    return 0;\n}\n",
        "hints": ["Check whether the condition allows the loop to run when i equals n."],
        "hidden_test_cases": [
            {"stdin": "5\n", "stdout": "1\n2\n3\n4\n5\n"},
            {"stdin": "1\n", "stdout": "1\n"},
        ],
        "position": 4,
    },
]


def seed_exercises(apps, schema_editor):
    Exercise = apps.get_model("workbench", "CPracticeExercise")
    manager = Exercise.objects.using(schema_editor.connection.alias)
    for exercise in EXERCISES:
        manager.update_or_create(slug=exercise["slug"], defaults=exercise)


class Migration(migrations.Migration):
    dependencies = [("workbench", "0077_group_imported_daily_tasks")]

    operations = [
        migrations.CreateModel(
            name="CPracticeExercise",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("slug", models.SlugField(max_length=80, unique=True)),
                ("title", models.CharField(max_length=120)),
                ("topic", models.CharField(max_length=80)),
                ("difficulty", models.CharField(
                    choices=[("BEGINNER", "Beginner"), ("EASY", "Easy"), ("INTERMEDIATE", "Intermediate")],
                    default="BEGINNER", max_length=16,
                )),
                ("exercise_type", models.CharField(
                    choices=[("CODE", "Code"), ("BUG_HUNT", "Bug hunt"), ("PREDICT", "Predict or complete")],
                    default="CODE", max_length=16,
                )),
                ("description", models.TextField()),
                ("recall_topic", models.CharField(max_length=80)),
                ("previous_topic_recall_code", models.TextField()),
                ("locked_prefix", models.TextField()),
                ("starter_code", models.TextField()),
                ("locked_suffix", models.TextField()),
                ("hints", models.JSONField(blank=True, default=list)),
                ("hidden_test_cases", models.JSONField(blank=True, default=list)),
                ("position", models.PositiveSmallIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"ordering": ("position", "pk")},
        ),
        migrations.RunPython(seed_exercises, migrations.RunPython.noop),
    ]
