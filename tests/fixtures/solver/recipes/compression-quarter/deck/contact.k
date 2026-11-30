*KEYWORD
$ contact 1: top platen (master, part 1001) - specimen (slave, part set 900). Coulomb FS = FD = &fric, DC = 0 (G3-13)
*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE_ID
$#     cid                                                                 heading
         1top platen
$#    ssid      msid     sstyp     mstyp    sboxid    mboxid       spr       mpr
       900      1001         2         3         0         0         1         1
$#      fs        fd        dc        vc       vdc    penchk        bt        dt
     &fric     &fric       0.0       0.0      20.0         0       0.0    1.0E20
$#     sfs       sfm       sst       mst      sfst      sfmt       fsf       vsf
       1.0       1.0       0.0       0.0       1.0       1.0       1.0       1.0
$ contact 2: bottom platen (master, part 1002) - specimen
*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE_ID
         2bottom platen
       900      1002         2         3         0         0         1         1
     &fric     &fric       0.0       0.0      20.0         0       0.0    1.0E20
       1.0       1.0       0.0       0.0       1.0       1.0       1.0       1.0
*END
