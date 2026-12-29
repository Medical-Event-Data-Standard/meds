import pyarrow as pa
import pytest
from flexible_schema.exceptions import TableValidationError

from meds import CodeMetadataSchema, complete_code_metadata


def test_code_metadata_from_data():
    """An ETL can collect the vocabulary from just the projected code column."""
    data = pa.table({"code": pa.chunked_array([["B", "A"], ["B", "C"]])})
    metadata = complete_code_metadata(data)
    CodeMetadataSchema.validate(metadata)
    assert metadata.schema == CodeMetadataSchema.schema()
    assert metadata["code"].to_pylist() == ["A", "B", "C"]
    assert metadata["description"].null_count == 3
    assert metadata["parent_codes"].null_count == 3
    assert complete_code_metadata([]).equals(metadata.slice(0, 0))


def test_code_metadata_from_shards():
    """Keep modifier rows and unused parent codes, adding missing codes only once."""
    metadata = pa.table(
        {"code": ["A", "A", "parent"], "modifier": [1, 2, None], "parent_codes": [["parent"], [], None]}
    ).replace_schema_metadata({"source": "example"})
    shards = (pa.table({"code": codes}) for codes in [["C", "A"], ["B", "C"]])
    result = complete_code_metadata(shards, metadata)
    assert result.schema.equals(metadata.schema, check_metadata=True)
    assert result.slice(0, len(metadata)).equals(metadata)
    assert result.slice(len(metadata)).to_pydict() == {
        "code": ["B", "C"],
        "modifier": [None, None],
        "parent_codes": [None, None],
    }
    CodeMetadataSchema.validate(result)
    assert complete_code_metadata(result.to_batches(), result).equals(result)


@pytest.mark.parametrize("codes", [["A", None], [1, 2]])
def test_code_metadata_rejects_invalid_codes(codes):
    with pytest.raises(ValueError, match="code"):
        complete_code_metadata(pa.table({"code": codes}))


def test_code_metadata_validates_existing_rows():
    with pytest.raises(TableValidationError, match="code"):
        complete_code_metadata([], pa.table({"code": ["A", None]}))


def test_code_metadata_preserves_required_extension_fields():
    schema = pa.schema([("code", pa.string()), pa.field("site", pa.string(), nullable=False)])
    metadata = pa.table({"code": ["A"], "site": ["hospital"]}, schema=schema)
    with pytest.raises(ValueError, match="site"):
        complete_code_metadata(pa.table({"code": ["B"]}), metadata)
