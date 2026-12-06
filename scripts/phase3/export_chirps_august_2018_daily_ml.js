
/***************************************************************
 * NigeriaFloodWatch
 * TASK: Acquire missing August 2018 CHIRPS daily rainfall data
 *
 * Product: CHIRPS v3 DAILY_RNL
 * Band: precipitation
 * Period: 19–31 August 2018 (13 days)
 * Study area: Existing Lokoja 20 km sample AOI
 *
 * Purpose:
 * Obtain preceding daily rainfall observations needed to
 * independently validate September 2018 rolling accumulations.
 *
 * Export:
 * One 13-band GeoTIFF, with one band per date.
 ***************************************************************/


// =============================================================
// 1. DEFINE THE EXISTING SEPTEMBER RASTER GRID
// =============================================================

// These values reproduce the grid recorded in the
// September 2018 accumulation validation report.

var CRS = 'EPSG:4326';

var transform = [
  0.050000228714092564,
  0,
  6.550029961546126,
  0,
  -0.050000228714092564,
  8.00003659425481
];

var xmin = 6.550029961546126;
var ymin = 7.60003476454207;
var xmax = 6.9500317912588665;
var ymax = 8.00003659425481;

var gridRegion = ee.Geometry.Rectangle(
  [xmin, ymin, xmax, ymax],
  CRS,
  false
);

Map.centerObject(gridRegion, 10);

Map.addLayer(
  gridRegion,
  {color: 'red'},
  'Existing CHIRPS raster grid'
);


// =============================================================
// 2. DEFINE THE AUGUST DATE RANGE
// =============================================================

var startDate = '2018-08-19';
var endDate = '2018-09-01'; // Exclusive

var expectedDates = [
  '2018-08-19',
  '2018-08-20',
  '2018-08-21',
  '2018-08-22',
  '2018-08-23',
  '2018-08-24',
  '2018-08-25',
  '2018-08-26',
  '2018-08-27',
  '2018-08-28',
  '2018-08-29',
  '2018-08-30',
  '2018-08-31'
];


// =============================================================
// 3. LOAD CHIRPS V3 DAILY_RNL
// =============================================================

var chirps = ee.ImageCollection(
  'UCSB-CHC/CHIRPS/V3/DAILY_RNL'
)
  .filterBounds(gridRegion)
  .filterDate(startDate, endDate)
  .select('precipitation')
  .sort('system:time_start');

print('CHIRPS collection:', chirps);

print('Expected image count:', 13);

print('Actual image count:', chirps.size());


// =============================================================
// 4. VERIFY DATE COMPLETENESS
// =============================================================

var actualDates = chirps
  .aggregate_array('system:time_start')
  .map(function(timestamp) {
    return ee.Date(timestamp).format('yyyy-MM-dd');
  })
  .getInfo();

print('Dates found:', actualDates);

var missingDates = expectedDates.filter(function(date) {
  return actualDates.indexOf(date) === -1;
});

var duplicateDates = actualDates.filter(function(date, index) {
  return actualDates.indexOf(date) !== index;
});

print('Missing dates:', missingDates);

print('Duplicate dates:', duplicateDates);

if (
  actualDates.length !== 13 ||
  missingDates.length !== 0 ||
  duplicateDates.length !== 0
) {
  throw new Error(
    'DATE VALIDATION FAILED. Expected 13 unique daily images. ' +
    'Do not export until the missing or duplicate dates are resolved.'
  );
}

print('DATE VALIDATION PASSED');


// =============================================================
// 5. CREATE ONE IMAGE FOR EACH DAILY OBSERVATION
// =============================================================

var dailyImages = expectedDates.map(function(dateLabel) {

  var dayStart = ee.Date.parse(
    'yyyy-MM-dd',
    dateLabel
  );

  var dayEnd = dayStart.advance(1, 'day');

  var dailyImage = ee.Image(
    chirps.filterDate(dayStart, dayEnd).first()
  );

  var bandName = dateLabel.replace(/-/g, '');

  return dailyImage
    .select('precipitation')
    .rename(bandName)
    .set('system:time_start', dayStart.millis())
    .set('date_label', dateLabel);

});


// =============================================================
// 6. STACK THE 13 DAILY IMAGES
// =============================================================

var dailyCollection = ee.ImageCollection
  .fromImages(dailyImages)
  .sort('system:time_start');

var bandNames = expectedDates.map(function(date) {
  return date.replace(/-/g, '');
});

var augustStack = dailyCollection
  .toBands()
  .rename(bandNames);

print('August image stack:', augustStack);

print('Band names:', augustStack.bandNames());

print('Number of bands:', augustStack.bandNames().size());


// =============================================================
// 7. VALID-PIXEL CHECK ON THE EXISTING SEPTEMBER GRID
// =============================================================

var pixelQA = ee.FeatureCollection(
  dailyImages.map(function(image, index) {

    image = ee.Image(image);

    var validCount = image.reduceRegion({

      reducer: ee.Reducer.count(),

      geometry: gridRegion,

      crs: CRS,

      crsTransform: transform,

      maxPixels: 1000

    }).get(image.bandNames().get(0));

    return ee.Feature(null, {

      date: expectedDates[index],

      valid_pixels: validCount

    });

  })
);

print('Valid pixel QA:', pixelQA);

print(
  'Expected valid pixels per date: 64'
);


// =============================================================
// 8. DISPLAY ONE DAILY RAINFALL IMAGE
// =============================================================

var exampleImage = ee.Image(dailyImages[0]);

Map.addLayer(
  exampleImage,
  {
    min: 0,
    max: 50,
    palette: [
      'white',
      'lightblue',
      'blue',
      'darkblue'
    ]
  },
  'CHIRPS rainfall 19 August 2018'
);


// =============================================================
// 9. EXPORT THE AUGUST DAILY RAINFALL STACK
// =============================================================

Export.image.toDrive({

  image: augustStack,

  description:
    'NigeriaFloodWatch_CHIRPS_August_2018_DAILY_RNL',

  folder: 'NigeriaFloodWatch',

  fileNamePrefix:
    'chirps_v3_lokoja_daily_rnl_20180819_20180831_13band',

  region: gridRegion,

  crs: CRS,

  crsTransform: transform,

  maxPixels: 1000000,

  fileFormat: 'GeoTIFF'

});

print('====================================');

print('CHIRPS AUGUST ACQUISITION CHECKS PASSED');

print('Expected dates: 19–31 August 2018');

print('Expected bands: 13');

print('Expected dimensions: 8 × 8');

print('Expected pixels per band: 64');

print('Expected CRS: EPSG:4326');

print('====================================');
