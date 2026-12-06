/***************************************************************
 * NigeriaFloodWatch — Task 5A, Action 3
 * Acquire a consistent 30-year CHIRPS v3 DAILY_RNL reference
 * record for Lokoja: 1 January 1981–31 December 2010.
 *
 * Source: UCSB-CHC/CHIRPS/V3/DAILY_RNL
 * Band: precipitation (mm/day)
 * Grid: existing Lokoja 8 x 8 CHIRPS sample grid, EPSG:4326
 *
 * Exports six five-year multiband GeoTIFFs plus a manifest.
 * Each band is one daily image; band names are YYYYMMDD.
 * The script checks expected dates before creating raster tasks.
 ***************************************************************/

// -------------------------------------------------------------
// 1. SOURCE AND EXISTING LOKOJA GRID
// -------------------------------------------------------------
var COLLECTION_ID = 'UCSB-CHC/CHIRPS/V3/DAILY_RNL';
var BAND = 'precipitation';
var CRS = 'EPSG:4326';

// Exact grid used by the existing Lokoja September 2018 sample
// and the August 2018 daily stack. Do not substitute scale alone.
var TRANSFORM = [
  0.050000228714092564, 0, 6.550029961546126,
  0, -0.050000228714092564, 8.00003659425481
];

var XMIN = 6.550029961546126;
var YMIN = 7.60003476454207;
var XMAX = 6.9500317912588665;
var YMAX = 8.00003659425481;

var lokojaGrid = ee.Geometry.Rectangle(
  [XMIN, YMIN, XMAX, YMAX], CRS, false
);

Map.centerObject(lokojaGrid, 10);
Map.addLayer(lokojaGrid, {color: 'red'}, 'Existing Lokoja CHIRPS grid');

// -------------------------------------------------------------
// 2. REFERENCE PERIOD AND FIVE-YEAR EXPORT CHUNKS
// -------------------------------------------------------------
var FIRST_YEAR = 1981;
var LAST_YEAR = 2010;

var DRIVE_FOLDER = 'NigeriaFloodWatch_CHIRPS_V3_RNL_1981_2010';

var CHUNKS = [
  [1981, 1985],
  [1986, 1990],
  [1991, 1995],
  [1996, 2000],
  [2001, 2005],
  [2006, 2010]
];

function pad2(value) {
  return String(value).padStart(2, '0');
}

function makeExpectedDateLabels(startYear, endYear) {
  var labels = [];

  var current = new Date(Date.UTC(startYear, 0, 1));
  var stop = new Date(Date.UTC(endYear + 1, 0, 1));

  while (current < stop) {
    labels.push(
      String(current.getUTCFullYear()) +
      pad2(current.getUTCMonth() + 1) +
      pad2(current.getUTCDate())
    );

    current.setUTCDate(current.getUTCDate() + 1);
  }

  return labels;
}

// -------------------------------------------------------------
// 3. LOAD THE DAILY RNL COLLECTION
// -------------------------------------------------------------
var fullDaily = ee.ImageCollection(COLLECTION_ID)
  .filterBounds(lokojaGrid)
  .filterDate('1981-01-01', '2011-01-01')
  .select(BAND)
  .sort('system:time_start');

print('Source collection:', COLLECTION_ID);
print('Reference period:', '1981-01-01 to 2010-12-31');
print('Expected daily images across the full period:', 10957);
print('Images returned for Lokoja:', fullDaily.size());

// -------------------------------------------------------------
// 4. BUILD A DATE-COMPLETENESS MANIFEST FOR EACH CHUNK
// -------------------------------------------------------------
var manifestFeatures = [];

CHUNKS.forEach(function (chunk) {
  var startYear = chunk[0];
  var endYear = chunk[1];

  var startDate = ee.Date.fromYMD(startYear, 1, 1);
  var endDateExclusive = ee.Date.fromYMD(endYear + 1, 1, 1);

  var expectedClient = makeExpectedDateLabels(
    startYear,
    endYear
  );

  var expectedServer = ee.List(expectedClient);

  var chunkCollection = fullDaily
    .filterDate(startDate, endDateExclusive)
    .sort('system:time_start');

  var actualLabels = ee.List(
    chunkCollection.aggregate_array('system:time_start')
  ).map(function (timestamp) {
    return ee.Date(timestamp).format('yyyyMMdd');
  });

  var uniqueLabels = actualLabels.distinct();

  var missingLabels = expectedServer.removeAll(actualLabels);

  var unexpectedLabels = actualLabels.removeAll(expectedServer);

  var actualCount = chunkCollection.size();

  var expectedCount = expectedClient.length;

  var duplicateCount = actualCount.subtract(uniqueLabels.size());

  var passes = actualCount.eq(expectedCount)
    .and(uniqueLabels.size().eq(expectedCount))
    .and(missingLabels.size().eq(0))
    .and(unexpectedLabels.size().eq(0));

  var status = ee.Algorithms.If(passes, 'PASS', 'FAIL');

  manifestFeatures.push(ee.Feature(null, {
    source_collection: COLLECTION_ID,
    product_variant: 'CHIRPS v3 DAILY_RNL',
    rainfall_band: BAND,
    units: 'mm/day',
    reference_period: '1981-01-01/2010-12-31',

    start_year: startYear,
    end_year: endYear,

    start_date: startDate.format('yyyy-MM-dd'),
    end_date_exclusive: endDateExclusive.format('yyyy-MM-dd'),

    expected_days: expectedCount,
    actual_images: actualCount,
    unique_date_labels: uniqueLabels.size(),
    duplicate_count: duplicateCount,

    missing_dates: missingLabels.join('|'),
    unexpected_dates: unexpectedLabels.join('|'),
    band_dates: actualLabels.join('|'),

    grid_crs: CRS,
    grid_width: 8,
    grid_height: 8,
    grid_transform: TRANSFORM.join(','),

    validation_status: status
  }));
});

var manifest = ee.FeatureCollection(manifestFeatures);

print(
  'Five-year date-completeness manifest (all six chunks must PASS):',
  manifest
);

// Export the manifest to Google Drive.
Export.table.toDrive({
  collection: manifest,
  description: 'NigeriaFloodWatch_CHIRPS_V3_RNL_1981_2010_manifest',
  folder: DRIVE_FOLDER,
  fileNamePrefix: 'chirps_v3_lokoja_daily_rnl_1981_2010_manifest',
  fileFormat: 'CSV'
});

// -------------------------------------------------------------
// 5. ONLY CREATE RASTER EXPORTS IF ALL DATE CHECKS PASS
// -------------------------------------------------------------
manifest.evaluate(function (result, error) {

  if (error || !result || !result.features) {
    print(
      'ERROR: Could not evaluate the date manifest. No raster exports created.',
      error
    );
    return;
  }

  var failed = result.features.filter(function (feature) {
    return feature.properties.validation_status !== 'PASS';
  });

  if (failed.length > 0) {
    print(
      'DATE VALIDATION FAILED. No raster exports created. Failed chunks:',
      failed
    );
    return;
  }

  print(
    'All six chunks passed date completeness. Creating six GeoTIFF exports.'
  );

  CHUNKS.forEach(function (chunk) {

    var startYear = chunk[0];
    var endYear = chunk[1];

    var startDate = ee.Date.fromYMD(startYear, 1, 1);

    var endDateExclusive = ee.Date.fromYMD(
      endYear + 1,
      1,
      1
    );

    var chunkCollection = fullDaily
      .filterDate(startDate, endDateExclusive)
      .sort('system:time_start');

    var actualLabels = ee.List(
      chunkCollection.aggregate_array('system:time_start')
    ).map(function (timestamp) {
      return ee.Date(timestamp).format('yyyyMMdd');
    });

    // Assign date labels as image indices, convert each daily image
    // into one band, and rename the stack bands to YYYYMMDD.
    var indexedCollection = chunkCollection.map(function (image) {

      var dateLabel = ee.Date(
        image.get('system:time_start')
      ).format('yyyyMMdd');

      return image.select(BAND)
        .rename(BAND)
        .set('system:index', dateLabel);

    }).sort('system:time_start');

    var dailyStack = indexedCollection
      .toBands()
      .rename(actualLabels)
      .set({
        source_collection: COLLECTION_ID,
        product_variant: 'CHIRPS v3 DAILY_RNL',
        rainfall_band: BAND,
        units: 'mm/day',
        start_year: startYear,
        end_year: endYear,
        date_band_convention: 'YYYYMMDD'
      });

    var outputName =
      'chirps_v3_lokoja_daily_rnl_' +
      startYear + '_' + endYear;

    Export.image.toDrive({
      image: dailyStack,
      description: outputName,
      folder: DRIVE_FOLDER,
      fileNamePrefix: outputName,
      region: lokojaGrid,
      crs: CRS,
      crsTransform: TRANSFORM,
      maxPixels: 1000000,
      fileFormat: 'GeoTIFF'
    });

  });

});

print('When validation passes, the Tasks tab will contain:');
print('6 five-year GeoTIFF exports + 1 CSV manifest');

print(
  'Do not calculate anomalies until the downloaded rasters pass the local audit.'
);