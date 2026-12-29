"""Helpers for building code metadata during a MEDS ETL."""

from collections.abc import Iterable

import pyarrow as pa
import pyarrow.compute as pc

from .schema import CodeMetadataSchema, DataSchema


def complete_code_metadata(
    data: pa.Table | pa.RecordBatch | Iterable[pa.Table | pa.RecordBatch],
    metadata: pa.Table | None = None,
) -> pa.Table:
    """Build or complete code metadata from MEDS events.

    Args:
        data: A table, record batch, or iterable of either. Only the non-null string `code` column
            is needed, so an ETL can project it while reading shards.
        metadata: An existing code metadata table, including any modifier or extension columns.

    Returns:
        A table preserving all existing rows and appending one row per missing code in sorted order.
        Other fields in the new rows are null. If metadata is omitted, use the standard schema.

    Raises:
        ValueError: If the event codes are null or not strings, or if a new row would require a null
            in a non-nullable metadata field.
    """
    if metadata is None:
        metadata = CodeMetadataSchema.schema().empty_table()
    else:
        CodeMetadataSchema.validate(metadata)

    if isinstance(data, pa.Table | pa.RecordBatch):
        data = [data]

    # Deduplicate in Arrow before collecting the vocabulary across shards.
    missing = set()
    for batch in data:
        codes = batch[DataSchema.code_name]
        if codes.type != DataSchema.code_dtype or codes.null_count:
            raise ValueError("Expected a non-null string column named 'code' in the event data.")
        missing.update(pc.unique(codes).to_pylist())
    missing.difference_update(pc.unique(metadata[CodeMetadataSchema.code_name]).to_pylist())
    if not missing:
        return metadata

    columns = []
    for field in metadata.schema:
        if field.name == CodeMetadataSchema.code_name:
            columns.append(pa.array(sorted(missing), type=field.type))
        elif field.nullable:
            columns.append(pa.nulls(len(missing), type=field.type))
        else:
            raise ValueError(f"Cannot fill non-nullable metadata column {field.name!r} for new codes.")
    return pa.concat_tables([metadata, pa.Table.from_arrays(columns, schema=metadata.schema)])
