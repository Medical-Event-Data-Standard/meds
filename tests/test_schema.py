import datetime

import jsonschema
import pyarrow as pa
import pytest
from flexible_schema.exceptions import TableValidationError

from meds import (
    CodeMetadataSchema,
    DataSchema,
    DatasetMetadataSchema,
    LabelSchema,
    SubjectSplitSchema,
    held_out_split,
    train_split,
    tuning_split,
)


def test_consistency():
    assert DataSchema.code_name == CodeMetadataSchema.code_name
    assert DataSchema.code_dtype == CodeMetadataSchema.code_dtype
    assert DataSchema.subject_id_name == SubjectSplitSchema.subject_id_name
    assert DataSchema.subject_id_dtype == SubjectSplitSchema.subject_id_dtype
    assert DataSchema.subject_id_name == LabelSchema.subject_id_name
    assert DataSchema.subject_id_dtype == LabelSchema.subject_id_dtype
    assert DataSchema.time_dtype == LabelSchema.prediction_time_dtype


def test_data_schema():
    """Test that mock data follows the data schema."""
    # Each element in the list is a row in the table
    raw_data = [
        {
            "subject_id": 123,
            "time": datetime.datetime(2020, 1, 1, 12, 0, 0),
            "code": "some_code",
            "text_value": "Example",
            "numeric_value": 10.0,
        }
    ]

    _ = DataSchema.align(pa.Table.from_pylist(raw_data))


def test_code_metadata_schema():
    """Test that mock code metadata follows the schema."""
    # Each element in the list is a row in the table
    code_metadata = [
        {
            "code": "some_code",
            "description": "foo",
            "parent_codes": ["parent_codes"],
        }
    ]

    _ = CodeMetadataSchema.align(pa.Table.from_pylist(code_metadata))


def test_subject_splits_schema():
    """Test that mock data follows the data schema."""
    # Each element in the list is a row in the table
    subject_splits_data = [
        {"subject_id": 123, "split": train_split},
        {"subject_id": 123, "split": tuning_split},
        {"subject_id": 123, "split": held_out_split},
        {"subject_id": 123, "split": "special"},
    ]

    _ = SubjectSplitSchema.align(pa.Table.from_pylist(subject_splits_data))


def test_label_schema():
    """Test that mock label data follows the label schema."""
    # Each element in the list is a row in the table

    base_label = {
        "subject_id": 123,
        "prediction_time": datetime.datetime(2020, 1, 1, 12, 0, 0),
    }

    for label_col in [
        {"boolean_value": True},
        {"integer_value": 4},
        {"float_value": 0.4},
        {"categorical_value": "text"},
    ]:
        _ = LabelSchema.align(pa.Table.from_pylist([base_label | label_col]))


def test_label_schema_timing_columns():
    """The label timing columns are optional, nullable durations, and may be negative."""
    rows = [
        {
            "subject_id": 1,
            "prediction_time": datetime.datetime(2020, 1, 1),
            "boolean_value": True,
            "time_to_label_event": datetime.timedelta(days=3),
            "time_to_label_window_start": datetime.timedelta(hours=-1),
            "time_to_label_window_end": datetime.timedelta(days=3),
        },
        {
            "subject_id": 2,
            "prediction_time": datetime.datetime(2020, 1, 1),
            "boolean_value": False,
            "time_to_label_event": None,
            "time_to_label_window_start": None,
            "time_to_label_window_end": datetime.timedelta(days=30),
        },
        {
            # A labeler that knows none of the times for this sample.
            "subject_id": 3,
            "prediction_time": datetime.datetime(2020, 1, 1),
            "boolean_value": True,
            "time_to_label_event": None,
            "time_to_label_window_start": None,
            "time_to_label_window_end": None,
        },
    ]
    aligned = LabelSchema.align(pa.Table.from_pylist(rows))
    LabelSchema.validate(aligned)
    expected_nulls = {
        "time_to_label_event": 2,
        "time_to_label_window_start": 2,
        "time_to_label_window_end": 1,
    }
    for column, nulls in expected_nulls.items():
        assert aligned.schema.field(column).type == pa.duration("us")
        assert aligned.column(column).null_count == nulls

    # Omitted wholesale, they are not required.
    LabelSchema.validate(
        pa.Table.from_pylist([{k: v for k, v in rows[0].items() if not k.startswith("time_to_")}])
    )


def test_dataset_metadata_schema():
    """Test that mock metadata follows dataset_metadata schema."""
    metadata = {
        "dataset_name": "Test DataSchemaset",
        "dataset_version": "1.0",
        "etl_name": "Test ETL",
        "etl_version": "1.0",
    }

    try:
        DatasetMetadataSchema.validate(metadata)
        jsonschema.validate(instance=metadata, schema=DatasetMetadataSchema.schema())

        dataset_metadata = DatasetMetadataSchema(**metadata)
        jsonschema.validate(instance=dataset_metadata.to_dict(), schema=DatasetMetadataSchema.schema())
    except Exception as e:
        raise AssertionError(f"DataSchemaset metadata does not follow schema: {e}") from e


def test_dataset_metadata_synthetic():
    """An omitted flag is distinct from an explicit declaration of non-synthetic data."""
    assert "synthetic" not in DatasetMetadataSchema(dataset_name="Example").to_dict()
    for value in (True, False):
        metadata = {"synthetic": value}
        DatasetMetadataSchema.validate(metadata)
        assert DatasetMetadataSchema(**metadata).to_dict()["synthetic"] is value


@pytest.mark.parametrize("value", ["false", 0, None])
def test_dataset_metadata_rejects_non_boolean_synthetic(value):
    with pytest.raises(TableValidationError):
        DatasetMetadataSchema.validate({"synthetic": value})
